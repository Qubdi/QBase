"""Port of node-reference:server/test/introspect-sqlserver-unit.test.ts (37 cases). White-box: qbase.introspect.sqlserver
(module not built yet). No SQL Server is needed: the Node file used pure functions and a fake pool.

Contract chosen (snake_case of the Node names; the metadata dict keeps the keys the Node metadata JSON has):
  mssql_column_shape(type, max_length, precision, scale) -> {"character_maximum_length": str|None,
      "precision": {"precision": int, "scale": int|None} | None}
  build_pk_defs(rows) / build_fk_defs(rows): rows are dicts with the Node keys (schema, table, column, ord, ...);
      the results are lists of dicts that add pk_def / fk_def (a missing on_delete / on_update is None or absent)
  SQLSERVER_QUERIES: dict name -> SQL text, with the Node names (server, privileges, tables, views, columns,
      primaryKeys, foreignKeys, indexes, checks, aliasTypes)
  schemas_param(list[str]) -> str ('' for none, else compact JSON of the list)
  pinned_connector({"address": ip}, port) -> async connect(target, options, signal) where target is
      {"host", "port"} and signal has `.aborted` and `.reason`; refuses another host or port with an error matching
      'redirect' without dialling; a refused connection raises ConnectionRefusedError; an aborted signal raises its reason
  SqlServerIntrospector(pool): `await introspect(schemas=[])` -> metadata dict; the pool has request() -> object with
      input(...) and `async query(text) -> {"recordset": [...]}`, and `async close()`
  is_privileged_row(row | None) -> bool ; alias_base_type(base, max_length, precision, scale) -> str
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass

import pytest

from helpers import impl


def ss():
    return impl("qbase.introspect.sqlserver")


def rg():
    return impl("qbase.introspect.readonly_guard")


class TestMssqlColumnShape:
    def test_halves_byte_lengths_for_unicode_types_and_keeps_max_readable(self):
        f = ss().mssql_column_shape
        assert f("nvarchar", 240, 0, 0)["character_maximum_length"] == "120"
        assert f("nchar", 20, 0, 0)["character_maximum_length"] == "10"
        assert f("nvarchar", -1, 0, 0)["character_maximum_length"] == "max"
        assert f("varchar", -1, 0, 0)["character_maximum_length"] == "max"

    def test_uses_byte_length_as_is_for_single_byte_and_binary_types(self):
        f = ss().mssql_column_shape
        assert f("varchar", 40, 0, 0)["character_maximum_length"] == "40"
        assert f("char", 8, 0, 0)["character_maximum_length"] == "8"
        assert f("varbinary", 16, 0, 0)["character_maximum_length"] == "16"

    def test_reports_precision_and_scale_for_exact_numerics(self):
        f = ss().mssql_column_shape
        assert f("decimal", 9, 10, 2)["precision"] == {"precision": 10, "scale": 2}
        assert f("numeric", 5, 5, 0)["precision"] == {"precision": 5, "scale": 0}

    def test_treats_scale_as_fractional_second_precision_for_date_time_types(self):
        f = ss().mssql_column_shape
        assert f("datetime2", 8, 27, 3)["precision"] == {"precision": 3, "scale": None}
        assert f("time", 5, 16, 7)["precision"] == {"precision": 7, "scale": None}
        assert f("datetimeoffset", 10, 34, 7)["precision"] == {"precision": 7, "scale": None}

    def test_ignores_types_where_length_and_precision_are_fixed(self):
        f = ss().mssql_column_shape
        assert f("int", 4, 10, 0) == {"character_maximum_length": None, "precision": None}
        assert f("bit", 1, 1, 0) == {"character_maximum_length": None, "precision": None}
        assert f("INT", 4, 10, 0)["precision"] is None


class TestBuildPkDefs:
    def test_orders_composite_key_columns_and_writes_one_definition_per_table(self):
        out = ss().build_pk_defs(
            [
                {"schema": "s", "table": "t", "column": "b", "ord": 2},
                {"schema": "s", "table": "t", "column": "a", "ord": 1},
                {"schema": "s", "table": "u", "column": "id", "ord": 1},
            ]
        )
        assert [p["column"] for p in out if p["table"] == "t"] == ["a", "b"]
        assert next(p for p in out if p["table"] == "t")["pk_def"] == "PRIMARY KEY (a, b)"
        assert next(p for p in out if p["table"] == "u")["pk_def"] == "PRIMARY KEY (id)"

    def test_handles_no_keys(self):
        assert ss().build_pk_defs([]) == []


def fk_row(**over):
    return {
        "schema": "shop",
        "table": "orders",
        "column": "customer_id",
        "foreign_key_name": "fk1",
        "reference_schema": "dbo",
        "reference_table": "customers",
        "reference_column": "id",
        "on_delete": "CASCADE",
        "on_update": "NO_ACTION",
        "ord": 1,
        **over,
    }


class TestBuildFkDefs:
    def test_writes_the_definition_with_on_delete_on_update_actions(self):
        [fk] = ss().build_fk_defs([fk_row()])
        assert fk["fk_def"] == (
            "FOREIGN KEY (customer_id) REFERENCES dbo.customers (id) ON DELETE CASCADE ON UPDATE NO ACTION"
        )
        assert fk["foreign_key_name"] == "fk1"
        assert fk["reference_table"] == "customers"

    def test_turns_underscores_into_spaces_for_set_null_set_default(self):
        out = ss().build_fk_defs([fk_row(on_delete="SET_NULL", on_update="SET_DEFAULT")])
        assert out[0]["fk_def"].endswith("ON DELETE SET NULL ON UPDATE SET DEFAULT")

    def test_groups_multi_column_keys_in_column_order_and_repeats_the_definition(self):
        out = ss().build_fk_defs(
            [fk_row(column="b", reference_column="y", ord=2), fk_row(column="a", reference_column="x", ord=1)]
        )
        assert [f["column"] for f in out] == ["a", "b"]
        assert "FOREIGN KEY (a, b)" in out[0]["fk_def"]
        assert "(x, y)" in out[0]["fk_def"]
        assert out[1]["fk_def"] == out[0]["fk_def"]

    def test_keeps_different_constraints_on_the_same_table_apart(self):
        out = ss().build_fk_defs([fk_row(foreign_key_name="f1"), fk_row(foreign_key_name="f2", column="c")])
        assert len({f["fk_def"] for f in out}) == 2

    def test_defaults_a_missing_action_to_no_action(self):
        [fk] = ss().build_fk_defs([fk_row(on_delete=None, on_update=None)])
        assert fk["fk_def"].endswith("ON DELETE NO ACTION ON UPDATE NO ACTION")


class TestSqlServerCatalogQueries:
    def test_are_all_read_only(self):
        mod, g = ss(), rg()
        for name, sql in mod.SQLSERVER_QUERIES.items():
            g.assert_read_only_sql(sql)  # raises UnsafeSqlError naming the query otherwise
            assert name


class TestSchemaFilter:
    def test_binds_every_schema_as_an_element_of_a_json_array_so_a_comma_in_a_name_is_kept(self):
        f = ss().schemas_param
        assert f([]) == ""
        assert f(["dbo"]) == '["dbo"]'
        assert json.loads(f(["sales,eu", 'a"b', "dbo"])) == ["sales,eu", 'a"b', "dbo"]

    def test_reads_that_array_in_every_catalog_query_that_filters_by_schema(self):
        filtered = [q for q in ss().SQLSERVER_QUERIES.values() if "@schemas" in q]
        assert len(filtered) > 3
        for q in filtered:
            assert "OPENJSON(IIF(@schemas = '', '[]', @schemas))" in q
            assert "STRING_SPLIT" not in q


@dataclass
class Signal:
    aborted: bool = False
    reason: Exception | None = None


class TestPinnedConnector:
    @staticmethod
    async def listen(hits: list[str], servers: list):
        async def handle(_reader, writer):
            hits.append(writer.get_extra_info("sockname")[0])
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        servers.append(server)
        return server.sockets[0].getsockname()[1]

    def test_dials_the_vetted_address_on_the_vetted_port(self):
        pinned = ss().pinned_connector

        async def go():
            hits, servers = [], []
            try:
                port = await self.listen(hits, servers)
                connect = pinned({"address": "127.0.0.1"}, port)
                sock = await connect({"host": "127.0.0.1", "port": port}, None, Signal())
                for _ in range(200):  # the server's accept runs a moment after our connect returns
                    if hits:
                        break
                    await asyncio.sleep(0.01)
                assert hits == ["127.0.0.1"]
                getattr(sock, "close", lambda: None)()
            finally:
                for s in servers:
                    s.close()

        asyncio.run(go())

    def test_refuses_another_port_or_host_which_is_what_a_redirect_asks_for_without_dialling(self):
        pinned = ss().pinned_connector

        async def go():
            vetted_hits, other_hits, servers = [], [], []
            try:
                vetted = await self.listen(vetted_hits, servers)
                other = await self.listen(other_hits, servers)
                connect = pinned({"address": "127.0.0.1"}, vetted)
                with pytest.raises(ConnectionError, match="redirect"):
                    await connect({"host": "127.0.0.1", "port": other}, None, Signal())
                with pytest.raises(ConnectionError, match="redirect"):
                    await connect({"host": "127.0.0.2", "port": vetted}, None, Signal())
                # positive markers instead of a sleep: one real dial of the vetted address, and one connection of our
                # own to the other server. Accepts are in order, so a dial the refusals had made would be listed by now.
                good = await connect({"host": "127.0.0.1", "port": vetted}, None, Signal())
                _, sentinel = await asyncio.open_connection("127.0.0.1", other)
                for _ in range(500):
                    if vetted_hits and other_hits:
                        break
                    await asyncio.sleep(0.01)
                assert vetted_hits == ["127.0.0.1"]  # the real dial only
                assert other_hits == ["127.0.0.1"]  # the sentinel only
                getattr(good, "close", lambda: None)()
                sentinel.close()
            finally:
                for s in servers:
                    s.close()

        asyncio.run(go())

    def test_fails_when_the_connection_is_refused_and_when_already_aborted(self):
        pinned = ss().pinned_connector

        async def go():
            hits, servers = [], []
            port = await self.listen(hits, servers)
            servers.pop().close()
            await asyncio.sleep(0.02)
            connect = pinned({"address": "127.0.0.1"}, port)
            with pytest.raises(ConnectionRefusedError):
                await connect({"host": "127.0.0.1", "port": port}, None, Signal())
            with pytest.raises(TimeoutError, match="timed out"):
                await connect({"host": "127.0.0.1", "port": port}, None, Signal(True, TimeoutError("timed out")))

        asyncio.run(go())


ROWS = {
    "server": [{"database_name": "shop", "version": "Microsoft SQL Server 2022\n(X64)"}],
    "privileges": [],
    "tables": [{"schema": "dbo", "table": "people", "type": "BASE TABLE", "rows": 3}],
    "views": [],
    "columns": [
        {"schema": "dbo", "table": "people", "name": "first", "type": "nvarchar", "max_length": 40, "precision": 0, "scale": 0, "ordinal_position": 1, "nullable": False},
        {"schema": "dbo", "table": "people", "name": "upper_first", "type": "nvarchar", "max_length": 40, "precision": 0, "scale": 0, "ordinal_position": 2, "nullable": True, "generated_expression": "(upper([first]))", "generated_stored": True},
        {"schema": "dbo", "table": "people", "name": "age", "type": "int", "max_length": 4, "precision": 10, "scale": 0, "ordinal_position": 3, "nullable": True, "generated_expression": None, "generated_stored": None},
        # an alias type over nvarchar(40): the query answers the base type and the alias as domain
        {"schema": "dbo", "table": "people", "name": "nick", "type": "nvarchar", "domain": "nickname", "collation": "Latin1_General_CS_AS", "max_length": 40, "precision": 0, "scale": 0, "ordinal_position": 4, "nullable": True},
    ],
    "primaryKeys": [],
    "foreignKeys": [],
    "indexes": [
        {"schema": "dbo", "table": "people", "name": "ix_age", "column": "age", "index_type": "NONCLUSTERED", "unique": False, "primary": False, "where": "([age] IS NOT NULL)", "direction": "DESC", "column_position": 1},
        {"schema": "dbo", "table": "people", "name": "ix_first", "column": "first", "index_type": "NONCLUSTERED", "unique": True, "primary": True, "where": None, "direction": "ASC", "column_position": 1},
    ],
    "checks": [{"schema": "dbo", "table": "people", "expression": "([age]>=(0))"}],
    "aliasTypes": [
        {"schema": "dbo", "name": "nickname", "base": "nvarchar", "max_length": 40, "precision": 0, "scale": 0},
        {"schema": "sales", "name": "money_amt", "base": "decimal", "max_length": 9, "precision": 10, "scale": 2},
    ],
}


class FakePool:
    """The pool the Node test faked: request().input() is ignored, query(text) answers the rows of the matching query."""

    def __init__(self, queries: dict[str, str]):
        self.queries = queries

    def request(self):
        queries = self.queries

        class Request:
            def input(self, *_a, **_k):
                return None

            async def query(self, text: str):
                key = next(k for k, v in queries.items() if v == text)
                return {"recordset": ROWS[key]}

        return Request()

    async def close(self):
        return None


def introspect():
    mod = ss()
    return asyncio.run(mod.SqlServerIntrospector(FakePool(mod.SQLSERVER_QUERIES)).introspect(schemas=[]))


class TestMetadataChecksComputedColumnsIndexPredicatesFakePool:
    def test_lists_check_constraints_computed_columns_and_filter_predicates(self):
        meta = introspect()
        assert meta["check_constraints"] == [{"schema": "dbo", "table": "people", "expression": "([age]>=(0))"}]
        assert meta["custom_types"] == [
            {"schema": "dbo", "type": "nickname", "kind": "alias", "base_type": "nvarchar(20)"},
            {"schema": "sales", "type": "money_amt", "kind": "alias", "base_type": "decimal(10,2)"},
        ]
        assert [c["generated"] for c in meta["columns"]] == [
            None,
            {"expression": "(upper([first]))", "stored": True},
            None,
            None,
        ]
        assert [[i["direction"], i["where"]] for i in meta["indexes"]] == [
            ["DESC", "([age] IS NOT NULL)"],
            ["ASC", None],
        ]
        # CLI-039: the catalog's is_primary_key travels as `primary`
        assert [i["primary"] for i in meta["indexes"]] == [False, True]

    def test_db_006_alias_types_are_listed_in_custom_types_with_the_type_they_are_made_from(self):
        meta = introspect()
        assert [[t["type"], t["kind"], t["base_type"]] for t in meta["custom_types"]] == [
            ["nickname", "alias", "nvarchar(20)"],
            ["money_amt", "alias", "decimal(10,2)"],
        ]

    def test_db_006_an_alias_type_arrives_as_its_base_type_plus_the_alias_as_domain_sized_like_the_base(self):
        meta = introspect()
        nick = next(c for c in meta["columns"] if c["name"] == "nick")
        assert [nick["type"], nick["domain"], nick["character_maximum_length"]] == ["nvarchar", "nickname", "20"]
        # a column of a plain type has no domain
        assert all(c["domain"] is None for c in meta["columns"] if c["name"] != "nick")

    def test_db_019_the_collation_is_whatever_the_query_answers_and_the_query_answers_null_for_the_database_default(self):
        meta = introspect()
        assert [c["collation"] for c in meta["columns"]] == [None, None, None, "Latin1_General_CS_AS"]
        q = ss().SQLSERVER_QUERIES["columns"]
        assert "DATABASEPROPERTYEX(DB_NAME(), 'Collation')" in q
        import re

        assert re.search(r"THEN NULL ELSE c\.collation_name END AS collation", q)

    def test_db_004_columnstore_xml_and_spatial_indexes_are_listed_with_every_column_in_their_own_order(self):
        q = ss().SQLSERVER_QUERIES["indexes"]
        assert "i.type IN (3, 4, 5, 6)" in q
        # key indexes still read key columns only
        assert "ic.is_included_column = 0 AND ic.key_ordinal > 0" in q
        assert "ic.index_column_id" in q
        assert "i.type_desc AS index_type" in q

    def test_the_queries_ask_the_catalog_for_them(self):
        queries = ss().SQLSERVER_QUERIES
        assert "sys.check_constraints" in queries["checks"]
        assert "sys.computed_columns" in queries["columns"]
        assert "filter_definition" in queries["indexes"]
        assert "is_descending_key" in queries["indexes"]
        assert "i.is_primary_key AS [primary]" in queries["indexes"]


class TestSqlServerLoginPrivileges:
    def test_refuses_a_sysadmin_or_a_db_owner_and_accepts_a_plain_login(self):
        f = ss().is_privileged_row
        assert f({"is_sysadmin": 1, "is_db_owner": 0}) is True
        assert f({"is_sysadmin": 0, "is_db_owner": 1}) is True
        assert f({"is_sysadmin": 0, "is_db_owner": 0}) is False
        # NULL is what the functions answer for a role that does not exist
        assert f({"is_sysadmin": None, "is_db_owner": None}) is False
        assert f(None) is False

    def test_reads_both_roles_with_one_registered_query(self):
        import re

        q = ss().SQLSERVER_QUERIES["privileges"]
        assert re.search(r"IS_SRVROLEMEMBER\('sysadmin'\)", q)
        assert re.search(r"IS_MEMBER\('db_owner'\)", q)


ALIAS_CASES = [
    ("nvarchar", 40, 0, 0, "nvarchar(20)"),
    ("nvarchar", -1, 0, 0, "nvarchar(max)"),
    ("varchar", 11, 0, 0, "varchar(11)"),
    ("varbinary", -1, 0, 0, "varbinary(max)"),
    ("char", 3, 0, 0, "char(3)"),
    ("decimal", 9, 10, 2, "decimal(10,2)"),
    ("numeric", 5, 5, 0, "numeric(5,0)"),
    ("datetime2", 8, 27, 3, "datetime2(3)"),
    ("int", 4, 10, 0, "int"),
    ("bit", 1, 1, 0, "bit"),
    ("DATE", 3, 10, 0, "date"),
]


class TestDb006TheTextAnAliasTypeIsMadeFrom:
    @pytest.mark.parametrize(("base", "max_length", "precision", "scale", "want"), ALIAS_CASES)
    def test_alias_base_type(self, base, max_length, precision, scale, want):
        assert ss().alias_base_type(base, max_length, precision, scale) == want
