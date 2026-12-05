"""Black-box half of node-reference:server/test/introspect-postgres.test.ts (16 of 25 cases; the other 9 are white-box in
tests/unit/test_introspect_postgres_unit.py). POST /introspect and /introspect/catalog over a real database.

Node built a PostgresIntrospector on a client it wrapped. Here the same database (the sample DDL of
introspect-pg-fixture.ts) is read through the server's routes; a recording proxy (introspect_pg.py) sits in front of it.
The traffic case: Node passed every recorded statement through assertReadOnlySql; the guard is not callable from here,
so each statement is checked as BEGIN READ ONLY / SET LOCAL / ROLLBACK or a statement that begins with SELECT or WITH
and holds no write keyword, which is weaker than the guard (and PostgreSQL itself enforces the read-only transaction).
Needs owner approval.
"""

from __future__ import annotations

import base64
import re
from urllib.parse import urlsplit

import psycopg
import pytest
from introspect_pg import ENV, RecordingProxy, connection, create_database, drop_database, statements, with_db

from helpers import Session

pytestmark = pytest.mark.config(**ENV)

DB = "qbase_py_intro_pg"

DDL = """
CREATE SCHEMA shop;
CREATE TYPE shop.order_status AS ENUM ('new', 'paid', 'shipped');

CREATE TABLE public.customers (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email       varchar(120) NOT NULL,
    full_name   text,
    balance     numeric(10,2) NOT NULL DEFAULT 0,
    tags        integer[],
    created_at  timestamp(3) without time zone NOT NULL DEFAULT now(),
    CONSTRAINT customers_email_key UNIQUE (email)
);
COMMENT ON TABLE public.customers IS 'People who buy things';
COMMENT ON COLUMN public.customers.email IS 'Login email';

CREATE TABLE shop.orders (
    id           serial PRIMARY KEY,
    customer_id  bigint NOT NULL,
    status       shop.order_status NOT NULL DEFAULT 'new',
    placed_at    timestamptz NOT NULL DEFAULT now(),
    note         char(8),
    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)
        REFERENCES public.customers (id) ON DELETE CASCADE ON UPDATE SET NULL
);
CREATE INDEX orders_placed_idx ON shop.orders (placed_at DESC);
CREATE INDEX customers_email_lower_idx ON public.customers (lower(email));

CREATE TABLE shop.order_items (
    order_id  integer NOT NULL,
    line_no   smallint NOT NULL,
    sku       varchar(40) NOT NULL,
    qty       integer NOT NULL DEFAULT 1,
    PRIMARY KEY (order_id, line_no),
    CONSTRAINT items_order_fk FOREIGN KEY (order_id)
        REFERENCES shop.orders (id) ON DELETE RESTRICT
);

CREATE VIEW shop.paid_orders AS
    SELECT id, customer_id FROM shop.orders WHERE note IS NOT NULL;
"""

WRITE_WORDS = re.compile(
    r"\b(insert|update|delete|create|drop|alter|truncate|grant|revoke|copy|vacuum|call|merge|do|lock)\b", re.I
)


class World:
    pass


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = World()
    w.s = s
    w.admin_url = with_db(database_url, "postgres")
    w.url = with_db(database_url, DB)
    create_database(w.admin_url, DB, DDL, ["public", "shop"])
    parts = urlsplit(database_url)
    w.proxy = RecordingProxy(parts.hostname, parts.port)
    w.user = s.register_user("intro@example.com")
    w.meta = post(w, {"schemas": []}).json()["metadata"]
    yield w
    w.proxy.close()
    drop_database(w.admin_url, DB)


def post(w, extra: dict | None = None, path: str = "/introspect", password: str | None = None):
    conn = connection(w.proxy, DB) if password is None else connection(w.proxy, DB, password)
    return w.s.client.post(path, headers=w.user.headers, json={"connection": conn, **(extra or {})})


def col(w, schema: str, table: str, name: str) -> dict:
    return next(c for c in w.meta["columns"] if c["schema"] == schema and c["table"] == table and c["name"] == name)


def text_of(definition: str) -> str:
    return base64.b64decode(definition).decode()


class TestPostgreSQLIntrospectionAgainstARealDatabase:
    def test_reads_database_name_and_version(self, w):
        assert w.meta["database_name"] == DB
        assert re.search(r"PostgreSQL", w.meta["version"])

    def test_finds_every_user_table_and_view_and_no_system_objects(self, w):
        m = w.meta
        # views are listed as tables too (type VIEW), as QBase's own scripts do
        assert sorted(f"{t['schema']}.{t['table']}" for t in m["tables"] if t["type"] != "VIEW") == [
            "public.customers",
            "shop.order_items",
            "shop.orders",
        ]
        assert [f"{t['schema']}.{t['table']}" for t in m["tables"] if t["type"] == "VIEW"] == ["shop.paid_orders"]
        assert [f"{v['schema']}.{v['view_name']}" for v in m["views"]] == ["shop.paid_orders"]
        # QBase expects view definitions base64-encoded (UTF-8 for PostgreSQL)
        assert re.search(r"note", text_of(m["views"][0]["view_definition"]))
        assert not any(c["schema"] in ("pg_catalog", "information_schema") for c in m["columns"])

    def test_reads_table_and_column_comments(self, w):
        assert next(t for t in w.meta["tables"] if t["table"] == "customers")["comment"] == "People who buy things"
        assert col(w, "public", "customers", "email")["comment"] == "Login email"
        assert col(w, "public", "customers", "id")["comment"] is None

    def test_reads_column_types_lengths_precision_nullability_and_defaults(self, w):
        def has(c: dict, **expected) -> None:
            for k, v in expected.items():
                assert c[k] == v, (k, c)

        has(col(w, "public", "customers", "email"), type="character varying", character_maximum_length="120", nullable=False)
        has(col(w, "public", "customers", "full_name"), type="text", nullable=True)
        has(col(w, "public", "customers", "balance"), type="numeric", precision={"precision": 10, "scale": 2}, default="0")
        has(
            col(w, "public", "customers", "created_at"),
            type="timestamp without time zone",
            precision={"precision": 3, "scale": None},
        )
        has(col(w, "shop", "orders", "note"), type="character", character_maximum_length="8")
        has(col(w, "shop", "orders", "status"), type="shop.order_status", default="'new'::shop.order_status")
        assert col(w, "shop", "order_items", "qty")["default"] == "1"

    def test_detects_identity_serial_columns_and_arrays(self, w):
        assert col(w, "public", "customers", "id")["is_identity"] is True
        assert col(w, "shop", "orders", "id")["is_identity"] is True  # serial -> nextval
        assert col(w, "shop", "order_items", "qty")["is_identity"] is False
        tags = col(w, "public", "customers", "tags")
        assert tags["type"] == "integer" and tags["is_array"] is True
        assert col(w, "public", "customers", "email")["is_array"] is False

    def test_keeps_column_order(self, w):
        cols = sorted((c for c in w.meta["columns"] if c["table"] == "customers"), key=lambda c: c["ordinal_position"])
        assert [c["name"] for c in cols] == ["id", "email", "full_name", "balance", "tags", "created_at"]

    def test_reads_primary_keys_including_composite_keys_in_order(self, w):
        def pk(t: str) -> list[str]:
            return [p["column"] for p in w.meta["pk_info"] if p["table"] == t]

        assert pk("customers") == ["id"]
        assert pk("orders") == ["id"]
        assert pk("order_items") == ["order_id", "line_no"]
        assert re.search(r"PRIMARY KEY", w.meta["pk_info"][0]["pk_def"])

    def test_reads_foreign_keys_with_on_delete_on_update_actions(self, w):
        def fk(name: str) -> dict:
            return next(f for f in w.meta["fk_info"] if f["foreign_key_name"] == name)

        got = fk("orders_customer_fk")
        assert {k: got[k] for k in ("schema", "table", "column", "reference_schema", "reference_table", "reference_column")} == {
            "schema": "shop",
            "table": "orders",
            "column": "customer_id",
            "reference_schema": "public",
            "reference_table": "customers",
            "reference_column": "id",
        }
        assert re.search(r"ON UPDATE SET NULL", got["fk_def"])
        assert re.search(r"ON DELETE CASCADE", got["fk_def"])
        assert re.search(r"ON DELETE RESTRICT", fk("items_order_fk")["fk_def"])
        assert len(w.meta["fk_info"]) == 2

    def test_reads_unique_constraints_and_indexes_with_direction_and_expressions(self, w):
        def idx(name: str) -> list[dict]:
            return [i for i in w.meta["indexes"] if i["name"] == name]

        (email,) = idx("customers_email_key")
        assert (email["column"], email["unique"], email["direction"]) == ("email", True, "ASC")
        (placed,) = idx("orders_placed_idx")
        assert (placed["column"], placed["unique"], placed["direction"], placed["index_type"]) == (
            "placed_at",
            False,
            "DESC",
            "btree",
        )
        assert re.search(r"lower", idx("customers_email_lower_idx")[0]["column"])
        pk_idx = idx("order_items_pkey")
        assert [i["column"] for i in pk_idx] == ["order_id", "line_no"]
        assert [i["column_position"] for i in pk_idx] == [1, 2]
        assert all(i["unique"] for i in pk_idx)
        # only the index behind the primary key says so (CLI-039)
        assert all(i["primary"] is True for i in pk_idx)
        assert idx("customers_email_key")[0]["primary"] is False

    def test_reads_enum_types(self, w):
        assert w.meta["custom_types"] == [
            {"schema": "shop", "type": "order_status", "kind": "enum", "values": ["new", "paid", "shipped"]}
        ]

    def test_lists_the_catalog_per_schema(self, w):
        res = post(w, path="/introspect/catalog")
        assert res.status_code == 200
        assert res.json()["schemas"] == [
            {"schema": "public", "tables": ["customers"], "views": []},
            {"schema": "shop", "tables": ["order_items", "orders"], "views": ["paid_orders"]},
        ]

    def test_respects_the_schema_filter(self, w):
        only = post(w, {"schemas": ["shop"]}).json()["metadata"]
        assert all(t["schema"] == "shop" for t in only["tables"])
        assert len(only["tables"]) == 3  # two tables and the view
        # the FK into public.customers is still reported; the table filter drops it when a table is deselected
        assert sorted(f["foreign_key_name"] for f in only["fk_info"]) == ["items_order_fk", "orders_customer_fk"]

    def test_never_sent_a_write_the_recorded_traffic_is_begin_read_only_set_local_selects_and_rollback(self, w):
        w.proxy.reset()
        assert post(w, {"schemas": []}).status_code == 200
        streams = [s for s in w.proxy.streams if s]
        assert len(streams) == 1
        sent = statements(bytes(streams[0]))
        assert len(sent) > 5
        assert sent[0] == "BEGIN READ ONLY"
        assert sum(1 for s in sent if s == "ROLLBACK") == 1
        for sql in sent:
            if sql in ("BEGIN READ ONLY", "ROLLBACK") or re.fullmatch(r"SET LOCAL statement_timeout = \d+", sql):
                continue
            assert re.match(r"\s*(select|with)\b", sql, re.I), sql
            assert not WRITE_WORDS.search(re.sub(r"'[^']*'|\"[^\"]*\"", "", sql)), sql

    def test_leaves_the_database_exactly_as_it_found_it(self, w):
        def count() -> int:
            with psycopg.connect(w.url, autocommit=True) as c:
                return c.execute(
                    "select count(*) from pg_class where relnamespace not in "
                    "(select oid from pg_namespace where nspname in ('pg_catalog','information_schema','pg_toast'))"
                ).fetchone()[0]

        before = count()
        second = post(w, {"schemas": []}).json()["metadata"]
        assert len(second["tables"]) == 4
        assert count() == before


class TestConnectPostgres:
    def test_connects_and_introspects(self, w):
        res = post(w, {"schemas": ["public"]})
        assert res.status_code == 200
        assert [t["table"] for t in res.json()["metadata"]["tables"]] == ["customers"]

    def test_fails_clearly_with_wrong_credentials(self, w):
        res = post(w, {"schemas": []}, password="wrong")
        assert res.status_code == 502
        assert res.json()["error"] == "connection_failed"
