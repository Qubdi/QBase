"""The `startMaintenance` half of node-reference:server/test/maintenance.test.ts (2 of 13 cases; the 11 others are black-box in
tests/blackbox/test_maintenance.py). White-box: qbase.maintenance (module not built yet).

Why white-box: the interval (one hour) is fixed in the server, so "again on every interval" and "stops when told"
cannot be seen from outside in a test of reasonable length.

Contract chosen: `start_maintenance(db, config, interval_ms=3_600_000)` runs the clean-up at once and then every
interval and returns an awaitable `stop()` that cancels the timer and waits for a run that is going; `config` has
audit_retention_days, snapshot_keep, drift_report_keep, dead_link_keep_days (0 keeps everything).
`create_db(url)` is qbase.db.client's pool factory, with `await close()`.
"""

from __future__ import annotations

import asyncio
import time

import psycopg

from helpers import Session, impl

CONFIG = {"audit_retention_days": 0, "snapshot_keep": 0, "drift_report_keep": 0, "dead_link_keep_days": 0}


def sessions_left(conn) -> list[str]:
    return [r[0] for r in conn.execute("select id from sessions where id in ('first','second','third','late')").fetchall()]


def expired(conn, user_id: str, sid: str) -> None:
    conn.execute("insert into sessions (id, user_id, expires_at) values (%s, %s, now() - interval '1 second')", (sid, user_id))


async def wait_for(check, seconds: float = 5.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if check():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("not done in time")


def test_cleans_up_at_once_again_on_every_interval_and_stops_when_told(session: Session, database_url):
    user = session.register_user("a@example.com")
    maintenance = impl("qbase.maintenance")
    db_client = impl("qbase.db.client")

    async def go(conn):
        db = db_client.create_db(database_url)
        try:
            expired(conn, user.id, "first")
            stop = maintenance.start_maintenance(db, CONFIG, 25)
            # the first run is immediate
            await wait_for(lambda: sessions_left(conn) == [])
            # a later interval picks up new work
            expired(conn, user.id, "second")
            await wait_for(lambda: sessions_left(conn) == [])
            await stop()
            # after stop() resolves nothing runs any more
            expired(conn, user.id, "third")
            await asyncio.sleep(0.1)
            assert sessions_left(conn) == ["third"]
        finally:
            await db.close()

    with psycopg.connect(database_url, autocommit=True) as conn:
        asyncio.run(go(conn))


def test_lets_the_first_run_finish_then_never_runs_again_after_an_immediate_stop(session: Session, database_url):
    user = session.register_user("a@example.com")
    maintenance = impl("qbase.maintenance")
    db_client = impl("qbase.db.client")

    async def go(conn):
        db = db_client.create_db(database_url)
        try:
            expired(conn, user.id, "first")
            stop = maintenance.start_maintenance(db, CONFIG, 60_000)
            await wait_for(lambda: sessions_left(conn) == [])  # the first run finished
            await stop()
            expired(conn, user.id, "late")
            await asyncio.sleep(0.05)
            assert sessions_left(conn) == ["late"]
        finally:
            await db.close()

    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("delete from sessions where id in ('first','second','third','late')")
        asyncio.run(go(conn))
