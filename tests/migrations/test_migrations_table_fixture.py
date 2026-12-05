"""tests/_spec/fixtures/migrations-table.json: `drizzle.__drizzle_migrations` and the schema a fresh database has after
every migration (columns, indexes, constraints), recorded from the Node server. The migrations are the ones the runner
applies; their hashes (sha256 of each file) and times come from the journal."""

from __future__ import annotations

import hashlib
import json

import pytest
from migration_runner import MIGRATIONS_DIR, journal_tags, throwaway_db

from conftest import FIXTURES

FIXTURE = json.loads((FIXTURES / "migrations-table.json").read_text())


def test_the_recorded_migration_hashes_and_times_are_those_of_the_journal():
    entries = json.loads((MIGRATIONS_DIR / "meta" / "_journal.json").read_text())["entries"]
    got = [
        {
            "id": i + 1,
            "hash": hashlib.sha256((MIGRATIONS_DIR / f"{e['tag']}.sql").read_bytes()).hexdigest(),
            "created_at": str(e["when"]),
        }
        for i, e in enumerate(entries)
    ]
    assert got == FIXTURE["migrations"]


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_migrations_fixture") as m:
        m.up_through(journal_tags()[-1])
        yield m


def test_a_fresh_database_has_the_recorded_columns(mig):
    rows = mig.rows(
        "select table_name, column_name, data_type, is_nullable, column_default from information_schema.columns "
        "where table_schema = 'public'"
    )
    key = lambda r: (r["table_name"], r["column_name"], r["data_type"], r["is_nullable"], r["column_default"])  # noqa: E731
    assert {key(r) for r in rows} == {key(r) for r in FIXTURE["columns"]}


def test_a_fresh_database_has_the_recorded_indexes(mig):
    rows = mig.rows("select tablename, indexname, indexdef from pg_indexes where schemaname = 'public'")
    key = lambda r: (r["tablename"], r["indexname"], r["indexdef"])  # noqa: E731
    assert {key(r) for r in rows} == {key(r) for r in FIXTURE["indexes"]}


def test_a_fresh_database_has_the_recorded_constraints(mig):
    rows = mig.rows(
        "select t.relname as table_name, c.conname, c.contype, pg_get_constraintdef(c.oid) as def "
        "from pg_constraint c join pg_class t on t.oid = c.conrelid join pg_namespace n on n.oid = t.relnamespace "
        "where n.nspname = 'public'"
    )
    # NOT NULL constraints are catalog rows from PostgreSQL 18 on; the oldest supported major (16) has none
    key = lambda r: (r["table_name"], r["conname"], r["contype"], r["def"])  # noqa: E731
    want = {key(r) for r in FIXTURE["constraints"] if r["contype"] != "n"}
    assert {key(r) for r in rows if r["contype"] != "n"} == want
