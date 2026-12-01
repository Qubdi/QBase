"""Black-box half of node-reference:server/test/introspect-extras.test.ts (13 of 14 cases; the guard case is white-box in
tests/unit/test_introspect_extras_unit.py). Checks, custom types, domains, generated columns, index details, read
through POST /introspect on a second database (the DDL of the Node file, in its own database).

Node called the introspector and `filterMetadata` directly; every case now reads the one answer of POST /introspect
(schemas: []), and "keeps checks of the chosen tables only" sends `tables: ["sales.events"]`, which the route filters
with the same function. file_fdw and the pg_index update need a superuser, so the DDL runs as the test cluster's admin;
the server reads through a read-only login.
"""

from __future__ import annotations

import base64
import re
from urllib.parse import urlsplit

import pytest

from helpers import Session
from introspect_pg import ENV, RecordingProxy, connection, create_database, drop_database, with_db

pytestmark = pytest.mark.config(**ENV)

DB = "qbase_py_intro_extras"

DDL = """
CREATE SCHEMA sales;
CREATE EXTENSION file_fdw;
CREATE SERVER csv_files FOREIGN DATA WRAPPER file_fdw;
CREATE FOREIGN TABLE sales.price_list (sku text, price numeric(10,2)) SERVER csv_files OPTIONS (filename '/dev/null', format 'csv');
CREATE TYPE sales.status AS ENUM ('new', 'paid', 'shipped');
CREATE TYPE sales.money_pair AS (amount numeric(12,2), currency char(3));
CREATE DOMAIN sales.email AS varchar(120) CHECK (VALUE LIKE '%@%');
CREATE DOMAIN public.pos_int AS integer CHECK (VALUE > 0);
CREATE TABLE sales.customers (
  id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  email sales.email NOT NULL,
  qty public.pos_int,
  first_name text NOT NULL,
  last_name text NOT NULL,
  full_name text GENERATED ALWAYS AS (first_name || ' ' || last_name) STORED,
  deleted_at timestamptz,
  score integer NOT NULL DEFAULT 0,
  state sales.status NOT NULL DEFAULT 'new',
  CONSTRAINT score_nonneg CHECK (score >= 0),
  CONSTRAINT name_len CHECK (length(first_name) < 100)
);
CREATE VIEW sales."Odd View" AS SELECT id AS "odd id" FROM sales.customers;
CREATE MATERIALIZED VIEW sales.customer_totals AS SELECT state, count(*) AS n FROM sales.customers GROUP BY state;
CREATE INDEX customers_score_desc ON sales.customers (score DESC, id);
CREATE INDEX customers_live ON sales.customers (last_name) WHERE deleted_at IS NULL;
CREATE UNIQUE INDEX customers_email_live ON sales.customers (email) WHERE deleted_at IS NULL;
CREATE INDEX customers_half_built ON sales.customers (first_name);
UPDATE pg_index SET indisvalid = false WHERE indexrelid = 'sales.customers_half_built'::regclass;
CREATE TABLE sales.events (
  id serial,
  at date NOT NULL,
  CONSTRAINT events_pk PRIMARY KEY (id, at),
  CONSTRAINT events_recent CHECK (at > DATE '2000-01-01')
) PARTITION BY RANGE (at);
CREATE TABLE sales.events_2024 PARTITION OF sales.events FOR VALUES FROM ('2024-01-01') TO ('2025-01-01');
CREATE TABLE sales.events_2025 PARTITION OF sales.events FOR VALUES FROM ('2025-01-01') TO ('2026-01-01');
CREATE TABLE sales.event_notes (
  event_id integer,
  at date,
  note text,
  CONSTRAINT event_notes_event FOREIGN KEY (event_id, at) REFERENCES sales.events (id, at)
);
"""


class World:
    pass


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = World()
    w.s = s
    w.admin_url = with_db(database_url, "postgres")
    create_database(w.admin_url, DB, DDL, ["public", "sales"])
    parts = urlsplit(database_url)
    w.proxy = RecordingProxy(parts.hostname, parts.port)
    w.user = s.register_user("extras@example.com")
    res = post(w, {"schemas": []})
    assert res.status_code == 200, res.text
    w.body = res.json()
    w.meta = w.body["metadata"]
    yield w
    w.proxy.close()
    drop_database(w.admin_url, DB)


def post(w, extra: dict | None = None):
    return w.s.client.post("/introspect", headers=w.user.headers, json={"connection": connection(w.proxy, DB), **(extra or {})})


def definition(w, name: str) -> str:
    view = next(v for v in w.meta["views"] if v["view_name"] == name)
    return base64.b64decode(view["view_definition"]).decode()


class TestChecksCustomTypesDomainsGeneratedColumnsIndexDetails:
    def test_lists_check_constraints_with_the_bare_expression_in_name_order(self, w):
        assert w.meta["check_constraints"] == [
            {"schema": "sales", "table": "customers", "expression": "(length(first_name) < 100)"},
            {"schema": "sales", "table": "customers", "expression": "(score >= 0)"},
            {"schema": "sales", "table": "events", "expression": "(at > '2000-01-01'::date)"},
        ]

    def test_lists_enum_and_composite_types(self, w):
        types = w.meta["custom_types"]
        assert {"schema": "sales", "type": "status", "kind": "enum", "values": ["new", "paid", "shipped"]} in types
        assert {
            "schema": "sales",
            "type": "money_pair",
            "kind": "composite",
            "fields": [
                {"field": "amount", "type": "numeric(12,2)"},
                {"field": "currency", "type": "character(3)"},
            ],
        } in types
        assert len(types) == 2

    def test_reports_a_domain_column_with_the_base_type_length_and_the_domain_name(self, w):
        def col(n: str) -> dict:
            return next(c for c in w.meta["columns"] if c["table"] == "customers" and c["name"] == n)

        email = col("email")
        assert (email["type"], email["character_maximum_length"], email["domain"]) == ("character varying", "120", "email")
        qty = col("qty")
        assert (qty["type"], qty["domain"]) == ("integer", "pos_int")
        assert col("first_name")["domain"] is None

    def test_reports_a_generated_column_by_its_expression_and_keeps_no_default_for_it(self, w):
        full = next(c for c in w.meta["columns"] if c["name"] == "full_name")
        assert full["generated"] == {"expression": "((first_name || ' '::text) || last_name)", "stored": True}
        assert full["default"] is None
        score = next(c for c in w.meta["columns"] if c["name"] == "score")
        assert score["generated"] is None
        assert score["default"] == "0"

    def test_reports_index_predicates_and_directions(self, w):
        def rows(n: str) -> list[dict]:
            return [i for i in w.meta["indexes"] if i["name"] == n]

        (live,) = rows("customers_live")
        assert (live["column"], live["where"], live["unique"]) == ("last_name", "(deleted_at IS NULL)", False)
        (email_live,) = rows("customers_email_live")
        assert (email_live["where"], email_live["unique"]) == ("(deleted_at IS NULL)", True)
        assert [[r["column"], r["direction"], r["where"]] for r in rows("customers_score_desc")] == [
            ["score", "DESC", None],
            ["id", "ASC", None],
        ]

    def test_leaves_out_an_index_that_a_failed_concurrently_build_left_invalid(self, w):
        # the catalog still lists it, but no query can use it
        assert not any(i["name"] == "customers_half_built" for i in w.meta["indexes"])
        assert any(i["name"] == "customers_live" for i in w.meta["indexes"])

    def test_quotes_the_names_in_a_view_definition_so_odd_ones_stay_one_identifier(self, w):
        assert re.match(r'^CREATE VIEW sales\."Odd View" AS ', definition(w, "Odd View"))

    def test_says_a_materialized_view_is_one_so_it_is_not_read_back_as_a_plain_view(self, w):
        assert re.match(r"^CREATE MATERIALIZED VIEW sales\.customer_totals AS ", definition(w, "customer_totals"))
        assert re.match(r"^CREATE VIEW ", definition(w, "Odd View"))

    def test_lists_a_foreign_table_with_its_columns_as_sql_server_lists_an_external_table(self, w):
        t = next(t for t in w.meta["tables"] if t["table"] == "price_list")
        assert (t["schema"], t["type"]) == ("sales", "BASE TABLE")
        assert [c["name"] for c in w.meta["columns"] if c["table"] == "price_list"] == ["sku", "price"]

    def test_lists_a_foreign_key_to_a_partitioned_table_once_not_once_per_partition(self, w):
        rows = [f for f in w.meta["fk_info"] if f["table"] == "event_notes"]
        assert [[r["column"], r["reference_table"], r["reference_column"]] for r in rows] == [
            ["event_id", "events", "id"],
            ["at", "events", "at"],
        ]

    def test_hides_a_partition_behind_its_parent_like_the_client_script(self, w):
        assert sorted(t["table"] for t in w.meta["tables"]) == [
            "Odd View",
            "customer_totals",
            "customers",
            "event_notes",
            "events",
            "price_list",
        ]
        assert not any(c["table"] == "events_2024" for c in w.meta["columns"])
        assert len([c for c in w.meta["check_constraints"] if c["table"] == "events"]) == 1

    def test_keeps_checks_of_the_chosen_tables_only_through_the_filter(self, w):
        only = post(w, {"schemas": [], "tables": ["sales.events"]}).json()["metadata"]
        assert len(only["check_constraints"]) == 1
        assert len(only["custom_types"]) == 2

    def test_post_introspect_returns_the_same_extras_over_http(self, w):
        body = w.meta
        assert len(body["check_constraints"]) == 3
        assert sorted(t["kind"] for t in body["custom_types"]) == ["composite", "enum"]
        assert next(c for c in body["columns"] if c["name"] == "full_name")["generated"]["stored"] is True
        assert next(i for i in body["indexes"] if i["name"] == "customers_live")["where"] == "(deleted_at IS NULL)"
        assert w.body["dialect"] == "postgresql"
