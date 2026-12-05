"""White-box half of node-reference:server/test/introspect-postgres.test.ts (9 of 25 cases; the other 16 are black-box in
tests/blackbox/test_introspect_postgres.py). Modules not built yet.

Contract chosen for the Python modules:
  qbase.introspect.typmod
      decode_typmod(type_name, typmod) -> {"character_maximum_length": str | None,
                                           "precision": {"precision": int, "scale": int | None} | None}
      split_array_type(text) -> {"base": str, "is_array": bool}
  qbase.introspect.filter.filter_metadata(metadata: dict, selected: list[str] | None) -> dict
      (an empty or missing selection returns the very same object)
  qbase.introspect.readonly_guard.assert_read_only_sql(sql) raises on anything that is not read-only
  qbase.introspect.postgres.POSTGRES_QUERIES: dict[name, sql]
      and `async with_read_only_transaction(conn, work)` over a psycopg AsyncConnection: BEGIN READ ONLY, SET LOCAL
      statement_timeout, await work(), always ROLLBACK.
"""

from __future__ import annotations

import asyncio

import psycopg
import pytest

from helpers import impl

SCHEMA_ERR = psycopg.errors.ReadOnlySqlTransaction


def typmod():
    return impl("qbase.introspect.typmod")


def flt():
    return impl("qbase.introspect.filter")


def pgmod():
    return impl("qbase.introspect.postgres")


def guard():
    return impl("qbase.introspect.readonly_guard")


class TestTypmodDecoding:
    def test_decodes_character_lengths(self):
        d = typmod().decode_typmod
        assert d("character varying", 124)["character_maximum_length"] == "120"
        assert d("character", 12)["character_maximum_length"] == "8"
        assert d("character varying", -1)["character_maximum_length"] is None
        assert d("bit", 5)["character_maximum_length"] == "5"

    def test_decodes_numeric_precision_and_scale(self):
        d = typmod().decode_typmod
        assert d("numeric", ((10 << 16) | 2) + 4)["precision"] == {"precision": 10, "scale": 2}
        assert d("numeric", -1)["precision"] is None
        assert d("numeric", ((5 << 16) | 0) + 4)["precision"] == {"precision": 5, "scale": 0}

    def test_decodes_time_precision_and_ignores_unrelated_types(self):
        d = typmod().decode_typmod
        assert d("timestamp without time zone", 3)["precision"] == {"precision": 3, "scale": None}
        assert d("timestamp with time zone", -1)["precision"] is None
        assert d("integer", 5) == {"character_maximum_length": None, "precision": None}
        assert d("text", 100) == {"character_maximum_length": None, "precision": None}

    def test_splits_array_types(self):
        s = typmod().split_array_type
        assert s("integer[]") == {"base": "integer", "is_array": True}
        assert s("text[][]") == {"base": "text", "is_array": True}
        assert s("text") == {"base": "text", "is_array": False}


META = {
    "database_name": "d",
    "version": "v",
    "tables": [
        {"schema": "a", "table": "t1"},
        {"schema": "a", "table": "t2"},
        {"schema": "b", "table": "t3"},
    ],
    "views": [{"schema": "a", "view_name": "v1"}],
    "columns": [
        {"schema": "a", "table": "t1", "name": "id", "type": "int", "ordinal_position": 1, "nullable": False},
        {"schema": "a", "table": "t2", "name": "id", "type": "int", "ordinal_position": 1, "nullable": False},
        {"schema": "b", "table": "t3", "name": "id", "type": "int", "ordinal_position": 1, "nullable": False},
    ],
    "pk_info": [
        {"schema": "a", "table": "t1", "column": "id", "pk_def": ""},
        {"schema": "b", "table": "t3", "column": "id", "pk_def": ""},
    ],
    "indexes": [],
    "fk_info": [
        {"schema": "a", "table": "t2", "column": "id", "foreign_key_name": "f1", "reference_schema": "a", "reference_table": "t1", "reference_column": "id", "fk_def": ""},
        {"schema": "a", "table": "t2", "column": "id", "foreign_key_name": "f2", "reference_schema": "b", "reference_table": "t3", "reference_column": "id", "fk_def": ""},
    ],
}


class TestFilterMetadata:
    def test_keeps_everything_for_an_empty_selection(self):
        assert flt().filter_metadata(META, None) is META
        assert flt().filter_metadata(META, []) is META

    def test_keeps_only_chosen_tables_and_foreign_keys_whose_both_ends_survive(self):
        out = flt().filter_metadata(META, ["a.t1", "a.t2"])
        assert [t["table"] for t in out["tables"]] == ["t1", "t2"]
        assert len(out["columns"]) == 2
        assert [p["table"] for p in out["pk_info"]] == ["t1"]
        assert [f["foreign_key_name"] for f in out["fk_info"]] == ["f1"]
        assert len(out["views"]) == 0


def test_sends_only_read_only_statements_every_query_passes_the_guard():
    queries, assert_read_only = pgmod().POSTGRES_QUERIES, guard().assert_read_only_sql
    for name, sql in queries.items():
        assert_read_only(sql)  # raises, naming `name` in the failure, if a query is not read-only


class TestReadOnlyTransactionProtection:
    def test_lets_postgresql_itself_reject_writes_inside_the_transaction_the_driver_uses(self, database_url):
        run = pgmod().with_read_only_transaction  # resolved outside any raises block

        async def go():
            conn = await psycopg.AsyncConnection.connect(database_url, autocommit=True)
            try:

                ran: list[str] = []

                async def sneaky():
                    ran.append("sneaky")
                    with pytest.raises(SCHEMA_ERR):
                        await conn.execute("CREATE TABLE sneaky (a int)")

                await run(conn, sneaky)

                async def again():
                    ran.append("again")
                    await conn.execute("SELECT 1")  # the transaction is usable again after the failure

                await run(conn, again)
                assert ran == ["sneaky", "again"]
                row = await (await conn.execute("select to_regclass('public.sneaky')")).fetchone()
                assert row[0] is None
            finally:
                await conn.close()

        asyncio.run(go())

    def test_rolls_back_and_releases_the_transaction_even_when_the_work_fails(self, database_url):
        run = pgmod().with_read_only_transaction

        async def go():
            conn = await psycopg.AsyncConnection.connect(database_url, autocommit=True)
            try:

                async def boom():
                    raise RuntimeError("boom")

                with pytest.raises(RuntimeError, match="boom"):
                    await run(conn, boom)
                # a following write outside the helper works again, so no transaction is left open
                await conn.execute("CREATE TEMP TABLE ok_after (a int)")
            finally:
                await conn.close()

        asyncio.run(go())
