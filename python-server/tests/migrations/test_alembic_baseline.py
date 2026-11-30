"""New (no Node original): the Alembic baseline of the Python server (qbase_server.db.migrate) over the Node server's
migration history. One Alembic revision per drizzle migration (0000 ... 0032), the same SQL.

A fresh database is migrated to the head; a database the Node server migrated (drizzle's own bookkeeping table, no
alembic_version) is adopted at the revision that matches and only the rest is applied; running twice changes nothing;
two servers starting together take turns."""

from __future__ import annotations

import threading

import psycopg
import pytest

from migration_runner import journal_tags, throwaway_db

HEAD = "0032"


def tables(mig) -> set[str]:
    rows = mig.rows("select table_name from information_schema.tables where table_schema = 'public'")
    return {r["table_name"] for r in rows}


def version(mig) -> str | None:
    if "alembic_version" not in tables(mig):
        return None
    rows = mig.rows("select version_num from alembic_version")
    return rows[0]["version_num"] if rows else None


def pretend_drizzle_recorded(mig, count: int) -> None:
    """what drizzle's migrator leaves behind: one row per applied migration"""
    mig.sql("create schema if not exists drizzle")
    mig.sql(
        "create table if not exists drizzle.__drizzle_migrations "
        "(id serial primary key, hash text not null, created_at bigint)"
    )
    for i in range(count):
        mig.sql("insert into drizzle.__drizzle_migrations (hash, created_at) values (%s, %s)", (f"hash-{i}", i))


def migrate(mig, **options) -> None:
    from qbase_server.db.migrate import run_migrations_sync

    run_migrations_sync(mig.url, **options)


def test_has_one_revision_for_every_node_migration():
    from qbase_server.db.migrate import journal_tags as own_tags

    assert own_tags() == journal_tags()
    assert len(journal_tags()) == 33
    assert journal_tags()[-1].startswith(HEAD)


def test_migrates_a_fresh_database_to_the_head():
    with throwaway_db("qbase_alembic_fresh") as mig:
        migrate(mig)
        assert version(mig) == HEAD
        assert {"users", "sessions", "diagrams", "audit_log", "lock_pokes"} <= tables(mig)
        # the head's own change is in: a person known to QAuth has no local password
        assert mig.rows(
            "select is_nullable from information_schema.columns where table_name = 'users' and column_name = 'password_hash'"
        ) == [{"is_nullable": "YES"}]


def test_leaves_a_migrated_database_alone_when_run_again():
    with throwaway_db("qbase_alembic_twice") as mig:
        migrate(mig)
        mig.sql("insert into users (email) values ('keep@example.com')")
        migrate(mig)
        assert version(mig) == HEAD
        assert mig.rows("select email from users") == [{"email": "keep@example.com"}]


def test_adopts_a_database_the_node_server_migrated_completely():
    with throwaway_db("qbase_alembic_adopt_all") as mig:
        mig.up_through("0032_qauth_accounts")
        pretend_drizzle_recorded(mig, 33)
        mig.sql("insert into users (email, password_hash) values ('old@example.com', 'x')")
        migrate(mig)  # nothing is applied twice: that would fail on the first "create table"
        assert version(mig) == HEAD
        assert mig.rows("select email from users") == [{"email": "old@example.com"}]


def test_adopts_a_database_the_node_server_migrated_only_part_of_the_way_and_applies_the_rest():
    with throwaway_db("qbase_alembic_adopt_part") as mig:
        mig.up_through("0030_live_viewers")
        pretend_drizzle_recorded(mig, 31)
        assert "lock_pokes" not in tables(mig)
        migrate(mig)
        assert version(mig) == HEAD
        assert "lock_pokes" in tables(mig)  # 0031
        assert mig.rows(
            "select column_name from information_schema.columns where table_name = 'users' and column_name = 'qauth_sub'"
        ) == [{"column_name": "qauth_sub"}]  # 0032


def test_refuses_a_database_that_is_ahead_of_this_server():
    with throwaway_db("qbase_alembic_ahead") as mig:
        mig.up_through("0032_qauth_accounts")
        pretend_drizzle_recorded(mig, 40)
        with pytest.raises(RuntimeError, match="40 migrations"):
            migrate(mig)


def test_two_servers_starting_together_take_turns():
    with throwaway_db("qbase_alembic_race") as mig:
        errors: list[BaseException] = []

        def run() -> None:
            try:
                migrate(mig)
            except BaseException as err:  # noqa: BLE001
                errors.append(err)

        threads = [threading.Thread(target=run) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=120)
        assert errors == []
        assert version(mig) == HEAD


def test_a_failing_migration_leaves_the_database_as_it_was(monkeypatch):
    import qbase_server.db.migrate as m

    with throwaway_db("qbase_alembic_fail") as mig:
        original = m.statements

        def broken(tag: str) -> list[str]:
            out = original(tag)
            return out + ["select * from a_table_that_is_not_there"] if tag.startswith("0010") else out

        monkeypatch.setattr(m, "statements", broken)
        with pytest.raises((psycopg.errors.UndefinedTable, Exception)):
            migrate(mig)
        monkeypatch.undo()
        # the whole run was one transaction: not even 0000 is left
        assert "users" not in tables(mig)
