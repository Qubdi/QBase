"""Runs the server's SQL migrations step by step against a throwaway database, for the migration tests.

The migrations are the drizzle folder of the Node server (`node-reference:server/src/db/migrations`: `meta/_journal.json` and one
`NNNN_name.sql` per entry, statements separated by `--> statement-breakpoint`), or the folder named by the environment
variable QBASE_MIGRATIONS_DIR (same layout). Like drizzle's migrator, all the pending migrations of one call run in one
transaction: a migration that fails leaves the database as it was.

    with throwaway_db("qbase_mig_x") as mig:
        mig.up_before("0017_users_must_change_password")      # the old shape
        mig.sql("insert into users ...")
        mig.up_through("0017_users_must_change_password")     # stops there; later migrations never change the result
        mig.rows("select ...")
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
from psycopg.rows import dict_row

from conftest import pg_url

REPO = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = Path(os.environ.get("QBASE_MIGRATIONS_DIR") or Path(__file__).resolve().parents[1] / "_spec" / "drizzle")
BREAKPOINT = "--> statement-breakpoint"


def journal_tags() -> list[str]:
    journal = json.loads((MIGRATIONS_DIR / "meta" / "_journal.json").read_text())
    return [e["tag"] for e in journal["entries"]]


def statements(tag: str) -> list[str]:
    return [s for s in (MIGRATIONS_DIR / f"{tag}.sql").read_text().split(BREAKPOINT) if s.strip()]


class Migrator:
    def __init__(self, url: str) -> None:
        self.url = url
        self.applied = 0  # how many journal entries are in the database
        self.conn = psycopg.connect(url, autocommit=True, row_factory=dict_row)

    def _stop(self, tag: str) -> int:
        tags = journal_tags()
        if tag not in tags or tags.index(tag) < 1:
            raise RuntimeError(f"no migration named {tag}")
        return tags.index(tag)

    def _apply_to(self, count: int) -> None:
        tags = journal_tags()
        if count <= self.applied:
            return
        # one transaction for everything pending, as drizzle's migrator does
        with psycopg.connect(self.url, row_factory=dict_row) as conn:
            for tag in tags[self.applied : count]:
                for statement in statements(tag):
                    conn.execute(statement)  # type: ignore[arg-type]
        self.applied = count

    def up_before(self, tag: str) -> None:
        """Every migration before `tag`: the database as it was just before it."""
        self._apply_to(self._stop(tag))

    def up_through(self, tag: str) -> None:
        """Every migration up to and including `tag`."""
        self._apply_to(self._stop(tag) + 1)

    # -- SQL for the test, on its own autocommit connection ------------------------------------------------------
    def sql(self, query: str, params: Any = None) -> None:
        self.conn.execute(query, params)  # type: ignore[arg-type]

    def rows(self, query: str, params: Any = None) -> list[dict[str, Any]]:
        return self.conn.execute(query, params).fetchall()  # type: ignore[arg-type]

    def close(self) -> None:
        self.conn.close()


@contextlib.contextmanager
def throwaway_db(name: str) -> Iterator[Migrator]:
    """A new empty database (dropped before and after), so neither the development nor the shared test database is
    touched."""
    with psycopg.connect(pg_url("postgres"), autocommit=True) as admin:
        admin.execute(f"drop database if exists {name} with (force)")
        admin.execute(f"create database {name}")
        mig = Migrator(pg_url(name))
        try:
            yield mig
        finally:
            mig.close()
            admin.execute(f"drop database if exists {name} with (force)")
