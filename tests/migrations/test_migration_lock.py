"""Port of node-reference:server/test/migration-lock.test.ts (1 case): replicas that start together must not run the migrations at
once. Black-box: Node called runMigrations from four pools; here four server processes are started at the same moment on
an empty database (start_target.extra with its own DATABASE_URL), each of which migrates at start-up.

The Node check read drizzle.__drizzle_migrations (more than 20 rows). The Python server keeps the same final schema but
may record its migrations elsewhere, so the check accepts either that table or Alembic's alembic_version, and also
requires the schema itself (public.diagrams).
"""

from __future__ import annotations

import threading

import psycopg
import pytest

from migration_helpers import drop_database, fresh_database, url_for

DATABASE = "qbase_migration_lock"


@pytest.fixture(scope="module")
def empty_database():
    fresh_database(DATABASE)
    yield url_for(DATABASE)
    drop_database(DATABASE)


def test_lets_four_replicas_start_at_once_on_an_empty_database(empty_database, start_target):
    errors: list[BaseException] = []

    def replica() -> None:
        try:
            with start_target.extra(DATABASE_URL=empty_database):
                pass
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=replica) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)
    assert not any(t.is_alive() for t in threads), "a replica did not finish"
    assert not errors, errors

    with psycopg.connect(empty_database, autocommit=True) as conn:
        if conn.execute("select to_regclass('drizzle.__drizzle_migrations')").fetchone()[0]:
            assert conn.execute("select count(*)::int from drizzle.__drizzle_migrations").fetchone()[0] > 20
        else:
            assert conn.execute("select count(*)::int from alembic_version").fetchone()[0] == 1
        assert conn.execute("select to_regclass('public.diagrams')").fetchone()[0] == "diagrams"
