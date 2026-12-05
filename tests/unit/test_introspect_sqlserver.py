"""Port of node-reference:server/test/introspect-sqlserver.test.ts (17 cases). White-box and needing a real SQL Server:
qbase.introspect.sqlserver. They skip when no SQL Server answers (see below).

Environment, as in Node (deploy/docker-compose.mssql.yml): MSSQL_SA_PASSWORD (without it the cases skip), MSSQL_PORT
(default 14333), host 127.0.0.1, user sa, database qubdi_sample_<random>, created for the run and dropped at the end. REQUIRE_MSSQL=1, or CI with the password set, turns
an unreachable server into a failure (the first case).

Contract chosen for the Python module:
  connect_sql_server(params: dict, target: dict, allow_privileged: bool = False) -> introspector      (coroutine)
  introspector.catalog() -> list[{"schema", "tables", "views"}]                                         (coroutine)
  introspector.introspect(schemas: list[str]) -> dict with the same keys as Node's DatabaseMetadata
      (database_name, version, tables, views, columns, pk_info, indexes, fk_info, custom_types), each row a dict
      with the snake_case keys of the Node test (character_maximum_length is a string, precision a dict)  (coroutine)
  introspector.sent_statements: list[str] - the text of every statement it has run (the Node test wrapped the pool)
  introspector.close()                                                                                   (coroutine)
  open_admin (tests/mssql_admin.py, not the server): raw connection with `await batch(text)` and `await close()`
  readonly_guard.assert_read_only_sql(text) raises UnsafeSqlError for a write
  PrivilegedLoginError is raised for a sysadmin login unless allow_privileged is true.
Each case imports the module first, so a missing module fails (an expected xfail) and is never taken for a skip.
"""

from __future__ import annotations

import asyncio
import base64
import os
import secrets
import socket

import pyodbc
import pytest

from helpers import impl
from mssql_admin import open_admin

HOST = "127.0.0.1"
PORT = int(os.environ.get("MSSQL_PORT", "14333"))
USER = "sa"
PASSWORD = os.environ.get("MSSQL_SA_PASSWORD", "")
# one database per run, so the fixture never drops or reuses a database someone else keeps on that server
DB = f"qubdi_sample_{secrets.token_hex(4)}"

DDL = [
    "CREATE SCHEMA shop",
    """CREATE TABLE dbo.customers (
        id          bigint IDENTITY(1,1) NOT NULL CONSTRAINT pk_customers PRIMARY KEY,
        email       nvarchar(120) NOT NULL,
        full_name   nvarchar(max) NULL,
        balance     decimal(10,2) NOT NULL CONSTRAINT df_customers_balance DEFAULT 0,
        created_at  datetime2(3) NOT NULL CONSTRAINT df_customers_created DEFAULT SYSUTCDATETIME(),
        CONSTRAINT uq_customers_email UNIQUE (email)
    )""",
    "EXEC sp_addextendedproperty N'MS_Description', N'People who buy things', N'SCHEMA', N'dbo', N'TABLE', N'customers'",
    "EXEC sp_addextendedproperty N'MS_Description', N'Login email', N'SCHEMA', N'dbo', N'TABLE', N'customers', N'COLUMN', N'email'",
    """CREATE TABLE shop.orders (
        id           int IDENTITY(1,1) NOT NULL PRIMARY KEY,
        customer_id  bigint NOT NULL,
        status       varchar(20) NOT NULL DEFAULT 'new',
        placed_at    datetimeoffset NOT NULL DEFAULT SYSDATETIMEOFFSET(),
        note         char(8) NULL,
        CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)
            REFERENCES dbo.customers (id) ON DELETE CASCADE ON UPDATE NO ACTION
    )""",
    "CREATE INDEX orders_placed_idx ON shop.orders (placed_at DESC)",
    """CREATE TABLE shop.order_items (
        order_id  int NOT NULL,
        line_no   smallint NOT NULL,
        sku       varchar(40) NOT NULL,
        qty       int NOT NULL DEFAULT 1,
        PRIMARY KEY (order_id, line_no),
        CONSTRAINT items_order_fk FOREIGN KEY (order_id)
            REFERENCES shop.orders (id) ON DELETE NO ACTION ON UPDATE CASCADE
    )""",
    "CREATE VIEW shop.paid_orders AS SELECT id, customer_id FROM shop.orders WHERE note IS NOT NULL",
    # alias types (DB-006): sized, scaled, max and plain
    "CREATE TYPE dbo.ssn_type FROM varchar(11) NOT NULL",
    "CREATE TYPE dbo.money_amt FROM decimal(10,2) NULL",
    "CREATE TYPE dbo.nickname FROM nvarchar(50) NULL",
    "CREATE TYPE dbo.blob_max FROM varbinary(max) NULL",
    "CREATE TYPE shop.stamp FROM datetime2(3) NOT NULL",
    "CREATE TYPE shop.flag_int FROM int NOT NULL",
    # a column collated unlike the database, a filtered index and a columnstore index (their catalog queries run for real)
    """CREATE TABLE dbo.events (
        id   int NOT NULL PRIMARY KEY,
        a    int NULL,
        b    int NULL,
        tag  varchar(10) COLLATE Latin1_General_CS_AS NULL,
        note varchar(10) NULL
    )""",
    "CREATE INDEX events_a_idx ON dbo.events (a DESC) WHERE a IS NOT NULL",
    "CREATE NONCLUSTERED COLUMNSTORE INDEX events_cs ON dbo.events (a, b)",
    # rows, so that "untouched" can mean the data too
    "INSERT dbo.customers (email) VALUES (N'a@example.com'), (N'b@example.com')",
    "INSERT shop.orders (customer_id, note) VALUES (1, 'x'), (2, NULL)",
    "INSERT dbo.events (id, a, b, tag, note) VALUES (1, 1, 2, 't', 'n')",
]


def required() -> bool:
    return os.environ.get("REQUIRE_MSSQL") == "1" or (bool(os.environ.get("CI")) and bool(PASSWORD))


def reachable() -> bool:
    if not PASSWORD:
        return False
    try:
        with socket.create_connection((HOST, PORT), timeout=3):
            return True
    except OSError:
        return False


def params(database: str = DB, password: str = PASSWORD) -> dict:
    return {
        "dialect": "sqlserver",
        "host": "localhost",
        "port": PORT,
        "database": database,
        "user": USER,
        "password": password,
        "ssl": False,
        "trustServerCertificate": True,
    }


TARGET = {"address": HOST, "family": 4}


def mod():
    return impl("qbase.introspect.sqlserver")


class World:
    pass


async def drop_database() -> None:
    master = await open_admin(params("master"))
    try:
        await master.batch(
            f"IF DB_ID('{DB}') IS NOT NULL BEGIN ALTER DATABASE {DB} SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE {DB}; END"
        )
    finally:
        await master.close()


@pytest.fixture(scope="module")
def world():
    sqlserver = mod()  # a missing module fails here, before any skip
    if not reachable():
        pytest.skip(
            "SQL Server introspection tests NOT RUN: no reachable SQL Server, see deploy/docker-compose.mssql.yml "
            "(REQUIRE_MSSQL=1 makes this a failure)"
        )
    loop = asyncio.new_event_loop()
    w = World()
    w.loop, w.m = loop, sqlserver

    async def setup():
        master = await open_admin(params("master"))
        await master.batch(f"CREATE DATABASE {DB}")
        await master.close()
        admin = await open_admin(params())
        for statement in DDL:
            await admin.batch(statement)
        await admin.close()
        w.intro = await sqlserver.connect_sql_server(params(), TARGET, True)
        w.meta = await w.intro.introspect([])

    async def teardown():
        await w.intro.close()
        await drop_database()

    try:
        loop.run_until_complete(setup())
        yield w
    finally:
        # a half-built world still has a database to drop; intro exists only after setup finished
        if hasattr(w, "intro"):
            loop.run_until_complete(teardown())
        else:
            loop.run_until_complete(drop_database())
        loop.close()


def run(w, coro):
    return w.loop.run_until_complete(coro)


def col(w, schema: str, table: str, name: str) -> dict:
    return next(c for c in w.meta["columns"] if c["schema"] == schema and c["table"] == table and c["name"] == name)


def subset(actual: dict, expected: dict) -> bool:
    return all(actual[k] == v for k, v in expected.items())


def test_sql_server_is_reachable_where_the_suite_requires_it():
    mod()
    if not required():
        pytest.skip("this run does not require SQL Server (REQUIRE_MSSQL=1, or CI with MSSQL_SA_PASSWORD set)")
    assert reachable(), "SQL Server did not answer, but this run requires it"


def test_reads_database_name_and_version(world):
    assert world.meta["database_name"] == DB
    assert "Microsoft SQL Server" in world.meta["version"]


def test_finds_every_user_table_and_view_and_no_system_objects(world):
    m = world.meta
    # views are listed as tables too (type VIEW), as QBase's own scripts do
    assert sorted(f"{t['schema']}.{t['table']}" for t in m["tables"] if t["type"] != "VIEW") == [
        "dbo.customers",
        "dbo.events",
        "shop.order_items",
        "shop.orders",
    ]
    assert [f"{t['schema']}.{t['table']}" for t in m["tables"] if t["type"] == "VIEW"] == ["shop.paid_orders"]
    assert [f"{v['schema']}.{v['view_name']}" for v in m["views"]] == ["shop.paid_orders"]
    # QBase expects view definitions base64-encoded (UTF-16LE for SQL Server)
    assert "note" in base64.b64decode(m["views"][0]["view_definition"]).decode("utf-16-le").lower()
    assert not any(c["schema"] in ("sys", "INFORMATION_SCHEMA") for c in m["columns"])


def test_reads_table_and_column_comments_from_extended_properties(world):
    assert next(t for t in world.meta["tables"] if t["table"] == "customers")["comment"] == "People who buy things"
    assert col(world, "dbo", "customers", "email")["comment"] == "Login email"
    assert col(world, "dbo", "customers", "id")["comment"] is None


def test_reads_types_lengths_precision_nullability_and_defaults(world):
    assert subset(
        col(world, "dbo", "customers", "email"),
        {"type": "nvarchar", "character_maximum_length": "120", "nullable": False},
    )
    assert subset(
        col(world, "dbo", "customers", "full_name"),
        {"type": "nvarchar", "character_maximum_length": "max", "nullable": True},
    )
    assert subset(
        col(world, "dbo", "customers", "balance"),
        {"type": "decimal", "precision": {"precision": 10, "scale": 2}, "default": "((0))"},
    )
    assert subset(
        col(world, "dbo", "customers", "created_at"),
        {"type": "datetime2", "precision": {"precision": 3, "scale": None}},
    )
    assert subset(
        col(world, "shop", "orders", "note"), {"type": "char", "character_maximum_length": "8", "nullable": True}
    )
    assert subset(col(world, "shop", "orders", "status"), {"type": "varchar", "character_maximum_length": "20"})
    assert col(world, "shop", "order_items", "qty")["default"] == "((1))"


def test_detects_identity_columns_and_keeps_column_order(world):
    assert col(world, "dbo", "customers", "id")["is_identity"] is True
    assert col(world, "shop", "orders", "id")["is_identity"] is True
    assert col(world, "shop", "order_items", "qty")["is_identity"] is False
    cols = sorted((c for c in world.meta["columns"] if c["table"] == "customers"), key=lambda c: c["ordinal_position"])
    assert [c["name"] for c in cols] == ["id", "email", "full_name", "balance", "created_at"]


def test_reads_primary_keys_including_composite_order(world):
    def pk(t: str) -> list[str]:
        return [p["column"] for p in world.meta["pk_info"] if p["table"] == t]

    assert pk("customers") == ["id"]
    assert pk("orders") == ["id"]
    assert pk("order_items") == ["order_id", "line_no"]
    assert next(p for p in world.meta["pk_info"] if p["table"] == "order_items")["pk_def"] == (
        "PRIMARY KEY (order_id, line_no)"
    )


def test_reads_foreign_keys_with_on_delete_on_update_actions(world):
    def fk(name: str) -> dict:
        return next(f for f in world.meta["fk_info"] if f["foreign_key_name"] == name)

    assert subset(
        fk("orders_customer_fk"),
        {
            "schema": "shop",
            "table": "orders",
            "column": "customer_id",
            "reference_schema": "dbo",
            "reference_table": "customers",
            "reference_column": "id",
        },
    )
    assert fk("orders_customer_fk")["fk_def"].endswith("ON DELETE CASCADE ON UPDATE NO ACTION")
    assert fk("items_order_fk")["fk_def"].endswith("ON DELETE NO ACTION ON UPDATE CASCADE")
    assert len(world.meta["fk_info"]) == 2


def test_reads_unique_constraints_and_indexes_with_direction(world):
    def idx(name: str) -> list[dict]:
        return [i for i in world.meta["indexes"] if i["name"] == name]

    (email,) = idx("uq_customers_email")
    assert subset(email, {"column": "email", "unique": True, "direction": "ASC"})
    (placed,) = idx("orders_placed_idx")
    assert subset(placed, {"column": "placed_at", "unique": False, "direction": "DESC"})
    pk = [i for i in world.meta["indexes"] if i["table"] == "order_items" and i["unique"]]
    assert [i["column"] for i in pk] == ["order_id", "line_no"]


def test_lists_the_catalog_and_respects_the_schema_filter(world):
    assert run(world, world.intro.catalog()) == [
        {"schema": "dbo", "tables": ["customers", "events"], "views": []},
        {"schema": "shop", "tables": ["order_items", "orders"], "views": ["paid_orders"]},
    ]
    only = run(world, world.intro.introspect(["shop"]))
    assert all(t["schema"] == "shop" for t in only["tables"])
    assert len(only["tables"]) == 3  # two tables and the view


def test_sent_only_read_only_statements(world):
    guard = impl("qbase.introspect.readonly_guard")
    sent = world.intro.sent_statements
    assert len(sent) > 5
    for text in sent:
        guard.assert_read_only_sql(text)  # raises on a write


SNAPSHOT_QUERIES = {
    "objects": "SELECT s.name AS [schema], o.name, o.type, o.modify_date FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id WHERE o.is_ms_shipped = 0 ORDER BY 1, 2",
    "rows": "SELECT t.name, SUM(p.rows) AS n FROM sys.tables t JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0, 1, 5) GROUP BY t.name ORDER BY 1",
    "data": "SELECT (SELECT SUM(CHECKSUM(email, balance)) FROM dbo.customers) AS c, (SELECT SUM(CHECKSUM(customer_id, status, note)) FROM shop.orders) AS o",
    "permissions": "SELECT class, major_id, grantee_principal_id, permission_name, state FROM sys.database_permissions ORDER BY 1, 2, 3, 4",
    "principals": "SELECT name, type, default_schema_name FROM sys.database_principals ORDER BY 1",
    "members": "SELECT role_principal_id, member_principal_id FROM sys.database_role_members ORDER BY 1, 2",
}


def test_leaves_the_database_untouched(world):
    """Objects (and their modify dates), the rows of every table, the data itself and the permissions are the same
    after introspection."""

    async def snapshot() -> dict:
        admin = await open_admin(params())
        try:
            return {name: await admin.batch(sql) for name, sql in SNAPSHOT_QUERIES.items()}
        finally:
            await admin.close()

    before = run(world, snapshot())
    assert sum(r["n"] for r in before["rows"]) >= 5  # the fixture seeded rows: a row count that never moves proves something
    run(world, world.intro.introspect([]))
    run(world, world.intro.introspect(["shop"]))
    assert run(world, snapshot()) == before


def test_refuses_a_sysadmin_login_unless_introspect_allow_privileged_is_1(world):
    # the fixture logs in as sa, a sysadmin
    with pytest.raises(world.m.PrivilegedLoginError):
        run(world, world.m.connect_sql_server(params(), TARGET))


def test_connects_through_connect_sql_server_with_a_vetted_address(world):
    async def go():
        i = await world.m.connect_sql_server(params(), TARGET, True)
        try:
            return [s["schema"] for s in await i.catalog()]
        finally:
            await i.close()

    assert run(world, go()) == ["dbo", "shop"]


def test_db_006_alias_types_are_listed_with_the_type_each_is_made_from(world):
    assert world.meta["custom_types"] == [
        {"schema": "dbo", "type": "blob_max", "kind": "alias", "base_type": "varbinary(max)"},
        {"schema": "dbo", "type": "money_amt", "kind": "alias", "base_type": "decimal(10,2)"},
        {"schema": "dbo", "type": "nickname", "kind": "alias", "base_type": "nvarchar(50)"},
        {"schema": "dbo", "type": "ssn_type", "kind": "alias", "base_type": "varchar(11)"},
        {"schema": "shop", "type": "flag_int", "kind": "alias", "base_type": "int"},
        {"schema": "shop", "type": "stamp", "kind": "alias", "base_type": "datetime2(3)"},
    ]


def test_db_006_a_schema_filter_keeps_only_the_alias_types_of_that_schema(world):
    only = run(world, world.intro.introspect(["shop"]))
    assert [t["type"] for t in only["custom_types"]] == ["flag_int", "stamp"]


def test_fails_with_wrong_credentials(world):
    """The server answered and refused the login: SQLSTATE 28000 "Login failed". An unreachable server or a missing
    driver raises another error (08001, IM002) and fails this case."""
    with pytest.raises(pyodbc.Error, match="Login failed for user") as err:
        run(world, world.m.connect_sql_server(params(password="wrong-password"), TARGET))
    assert err.value.args[0] == "28000"


def test_reads_a_collation_only_where_it_differs_from_the_database_and_lists_columnstore_and_filtered_indexes(world):
    """What the catalog queries answer on a real server (the unit tests only pin their SQL text)."""
    assert col(world, "dbo", "events", "tag")["collation"] == "Latin1_General_CS_AS"
    assert col(world, "dbo", "events", "note")["collation"] is None
    assert col(world, "dbo", "customers", "email")["collation"] is None
    events = [i for i in world.meta["indexes"] if i["table"] == "events"]
    columnstore = [i for i in events if i["name"] == "events_cs"]
    assert {i["index_type"] for i in columnstore} == {"NONCLUSTERED COLUMNSTORE"}
    assert sorted(i["column"] for i in columnstore) == ["a", "b"]
    (filtered,) = [i for i in events if i["name"] == "events_a_idx"]
    assert subset(filtered, {"column": "a", "direction": "DESC", "unique": False})
    assert "[a] IS NOT NULL" in filtered["where"]
    # key indexes list their key columns only
    assert [i["column"] for i in events if i["name"].startswith("PK__")] == ["id"]
