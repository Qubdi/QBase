"""Helpers for the migration tests (ports of node-reference:server/test/migration-helpers.ts). Not a test module.

The migration tests run one migration against a database that already holds data, each in its own throwaway
database on the test PostgreSQL. The oracle is the Node server's SQL migrations (node-reference:server/src/db/migrations, ordered by
meta/_journal.json); `apply_through` applies them the way drizzle's migrator does (one transaction per migration, the
file split at "--> statement-breakpoint"). The Python server keeps the same final schema, so these checks stay valid when
its own migrations (Alembic) replace the Node ones; only this runner changes then (set QBASE_MIGRATIONS_DIR to point at
another folder with the same layout, or replace `apply`).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import psycopg

from conftest import REPO, pg_url

MIGRATIONS_DIR = Path(os.environ.get("QBASE_MIGRATIONS_DIR") or Path(__file__).resolve().parents[1] / "_spec" / "drizzle")


def url_for(database: str) -> str:
    return pg_url(database)


def fresh_database(name: str) -> None:
    """Drops and creates the throwaway database `name`."""
    with psycopg.connect(pg_url("postgres"), autocommit=True) as admin:
        admin.execute(f"drop database if exists {name} with (force)")
        admin.execute(f"create database {name}")


def drop_database(name: str) -> None:
    with psycopg.connect(pg_url("postgres"), autocommit=True) as admin:
        admin.execute(f"drop database if exists {name} with (force)")


def tags() -> list[str]:
    journal = json.loads((MIGRATIONS_DIR / "meta" / "_journal.json").read_text())
    return [e["tag"] for e in journal["entries"]]


def _stop(tag: str) -> int:
    all_tags = tags()
    stop = all_tags.index(tag) if tag in all_tags else -1
    if stop < 1:
        raise RuntimeError(f"no migration named {tag}")
    return stop


def apply(conn: psycopg.Connection, selected: list[str]) -> None:
    """Applies the named migrations in order, each in one transaction."""
    for tag in selected:
        statements = [s for s in (MIGRATIONS_DIR / f"{tag}.sql").read_text().split("--> statement-breakpoint") if s.strip()]
        with conn.transaction():
            for statement in statements:
                conn.execute(statement)


def apply_before(conn: psycopg.Connection, tag: str) -> None:
    """Every migration before `tag`: the database as it was just before it."""
    apply(conn, tags()[: _stop(tag)])


def apply_through(conn: psycopg.Connection, tag: str) -> None:
    """The migrations from where `apply_before` stopped up to and including `tag` (a later one never changes what the
    test checks)."""
    stop = _stop(tag)
    apply(conn, tags()[stop : stop + 1])
