"""Runs the migrations (port of runMigrations in server/src/db/client.ts), with Alembic.

The history is the Node server's: each Alembic revision (0000 ... 0032) applies the SQL file of the drizzle migration of
the same number, unchanged, from migrations/sql/. A database the Node server migrated (it has drizzle's
`drizzle.__drizzle_migrations` and no `alembic_version`) is adopted: stamped at the revision that matches how many
migrations drizzle recorded, then upgraded from there. Replicas that start together take turns (a Postgres advisory
lock), and a statement that cannot get its table lock gives up (lock_timeout) and the run starts again."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config as AlembicConfig
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, create_engine, text
from sqlalchemy.exc import DBAPIError

from qbase_server.db.client import sqlalchemy_url

MIGRATION_LOCK = 7_155_001
MAINTENANCE_LOCK = 7_155_002

HERE = Path(__file__).resolve().parent
SQL_DIR = HERE / "migrations" / "sql"
BREAKPOINT = "--> statement-breakpoint"

# the SQLSTATE of a statement that gave up waiting for a lock
LOCK_NOT_AVAILABLE = "55P03"


def journal_tags() -> list[str]:
    journal = json.loads((SQL_DIR / "meta" / "_journal.json").read_text())
    return [e["tag"] for e in journal["entries"]]


def statements(tag: str) -> list[str]:
    return [s for s in (SQL_DIR / f"{tag}.sql").read_text().split(BREAKPOINT) if s.strip()]


def apply_sql(tag: str) -> None:
    """Called by a revision: runs the statements of one SQL file on the migration's own connection. They go to the
    driver as they are (no bind-parameter parsing: two of the files hold a `%`)."""
    from alembic import op

    raw = op.get_bind().connection.driver_connection
    assert raw is not None
    for statement in statements(tag):
        raw.execute(statement)  # type: ignore[arg-type]


def _alembic_config(connection: Connection) -> AlembicConfig:
    cfg = AlembicConfig()
    cfg.set_main_option("script_location", str(HERE / "migrations"))
    cfg.attributes["connection"] = connection
    return cfg


def _adopt_drizzle_history(connection: Connection) -> str | None:
    """The revision a database migrated by the Node server stands at, or None when there is nothing to adopt."""
    if MigrationContext.configure(connection).get_current_revision() is not None:
        return None
    has_table = connection.execute(text("select to_regclass('drizzle.__drizzle_migrations') is not null")).scalar()
    if not has_table:
        return None
    count = int(connection.execute(text("select count(*) from drizzle.__drizzle_migrations")).scalar() or 0)
    if count == 0:
        return None
    tags = journal_tags()
    if count > len(tags):
        raise RuntimeError(f"the database holds {count} migrations of the Node server, this server knows {len(tags)}")
    return tags[count - 1][:4]


def _migrate_once(url: str, lock_timeout_ms: int) -> None:
    engine = create_engine(
        sqlalchemy_url(url),
        connect_args={"options": f"-c lock_timeout={lock_timeout_ms}", "application_name": "qbase-migrate"},
        pool_size=2,
        max_overflow=0,
    )
    try:
        # one connection holds the advisory lock while the other runs the migrations
        with engine.connect() as lock_conn:
            lock_conn.execute(text("select pg_advisory_lock(:k)"), {"k": MIGRATION_LOCK})
            try:
                with engine.connect() as conn:
                    adopted = _adopt_drizzle_history(conn)
                    cfg = _alembic_config(conn)
                    if adopted is not None:
                        command.stamp(cfg, adopted)
                    command.upgrade(cfg, "head")
                    conn.commit()
            finally:
                lock_conn.rollback()
                lock_conn.execute(text("select pg_advisory_unlock(:k)"), {"k": MIGRATION_LOCK})
                lock_conn.commit()
    finally:
        engine.dispose()


def _is_lock_timeout(err: BaseException) -> bool:
    e: Any = err
    for _ in range(3):
        if e is None:
            return False
        if getattr(e, "sqlstate", None) == LOCK_NOT_AVAILABLE or getattr(e, "code", None) == LOCK_NOT_AVAILABLE:
            return True
        e = getattr(e, "orig", None) or e.__cause__
    return False


def run_migrations_sync(url: str, *, attempts: int = 20, retry_delay_seconds: float = 3.0, lock_timeout_ms: int = 10_000) -> None:
    """A migration that cannot get its table lock gives up instead of queueing and blocking every request behind it;
    the whole run is one transaction, so it is safe to start again once the other holder has finished."""
    for attempt in range(1, attempts + 1):
        try:
            _migrate_once(url, lock_timeout_ms)
            return
        except DBAPIError as err:
            if not _is_lock_timeout(err) or attempt >= attempts:
                raise
            time.sleep(retry_delay_seconds)


async def run_migrations(url: str, **options: Any) -> None:
    """The same, from async code: the migrations run on a worker thread."""
    import asyncio

    await asyncio.to_thread(run_migrations_sync, url, **options)
