"""Port of server/src/maintenance.ts: the clean-up that runs once at start and then every hour.

Every row removed here was already ignored by the readers; this only keeps the tables small. One step failing never skips
the ones after it. One server process at a time runs it (a Postgres advisory lock); the others skip that hour."""

from __future__ import annotations

import asyncio
import contextlib
import sys
from collections.abc import Awaitable, Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text

from qbase_server.db.client import Db
from qbase_server.db.migrate import MAINTENANCE_LOCK
from qbase_server.lib.safe_error import safe_error
from qbase_server.share.viewers import purge_expired_viewers

POKE_KEEP_DAYS = 1
AUDIT_BATCH = 5000
PRUNE_BATCH = 5000
STATS_BATCH = 50
STATS_BATCHES_PER_RUN = 200


def _now(now: datetime | None) -> datetime:
    return now or datetime.now(UTC)


async def purge_expired_sessions(db: Db, now: datetime | None = None) -> int:
    return await db.execute("delete from sessions where expires_at < :now", {"now": _now(now)})


async def purge_expired_mfa_challenges(db: Db, now: datetime | None = None) -> int:
    return await db.execute("delete from mfa_challenges where expires_at < :now", {"now": _now(now)})


async def purge_expired_counters(db: Db, now: datetime | None = None) -> int:
    return await db.execute("delete from rate_counters where expires_at < :now", {"now": _now(now)})


async def purge_expired_locks(db: Db, now: datetime | None = None) -> int:
    return await db.execute("delete from diagram_locks where expires_at < :now", {"now": _now(now)})


async def purge_old_pokes(db: Db, now: datetime | None = None) -> int:
    cutoff = _now(now) - timedelta(days=POKE_KEEP_DAYS)
    return await db.execute("delete from lock_pokes where created_at < :c", {"c": cutoff})


async def purge_dead_links(db: Db, days: float, now: datetime | None = None) -> int:
    """Share links that stopped working `days` or more ago (revoked, or past their expiry). 0 or less keeps everything."""
    if not days > 0:
        return 0
    cutoff = _now(now) - timedelta(days=days)
    return await db.execute(
        "delete from share_links where (revoked_at is not null and revoked_at < :c)"
        " or (expires_at is not null and expires_at < :c)",
        {"c": cutoff},
    )


async def _in_batches(db: Db, query: str, params: Mapping[str, Any], batch: int) -> int:
    total = 0
    while True:
        n = await db.execute(query, {**params, "batch": batch})
        total += n
        if n < batch:
            return total


async def purge_audit_log(db: Db, days: float, now: datetime | None = None, batch: int = AUDIT_BATCH) -> int:
    """Audit rows older than `days`, a batch at a time so a backlog never holds one long lock. 0 or less keeps everything."""
    if not days > 0:
        return 0
    cutoff = _now(now) - timedelta(days=days)
    return await _in_batches(
        db,
        "delete from audit_log where id in (select id from audit_log where at < :c limit :batch)",
        {"c": cutoff},
        batch,
    )


async def prune_snapshots(db: Db, keep: int, batch: int = PRUNE_BATCH) -> int:
    """Removes every version more than `keep` behind its diagram's newest one."""
    if not keep > 0:
        return 0
    return await _in_batches(
        db,
        """delete from snapshots where id in (
               select s.id from snapshots s
               join (select diagram_id, max(version) as newest from snapshots group by diagram_id) latest
                 on latest.diagram_id = s.diagram_id
               where s.version <= latest.newest - :keep
               limit :batch)""",
        {"keep": keep},
        batch,
    )


async def prune_drift_reports(db: Db, keep: int, batch: int = PRUNE_BATCH) -> int:
    """Removes every drift report beyond the newest `keep` of each diagram."""
    if not keep > 0:
        return 0
    return await _in_batches(
        db,
        """delete from drift_reports where id in (
               select id from (
                   select id, row_number() over (partition by diagram_id order by run_at desc, id desc) as place
                   from drift_reports) ranked
               where place > :keep
               limit :batch)""",
        {"keep": keep},
        batch,
    )


async def fill_stored_stats(db: Db, batch: int = STATS_BATCH, max_batches: int = STATS_BATCHES_PER_RUN) -> int:
    """Fills in the stored size of diagrams and the stored numbers of snapshots written before the app kept them, a few rows
    at a time; the next hourly run continues."""
    total = 0
    for _ in range(max_batches):
        diagrams_done = await db.execute(
            """update diagrams set stat_content_bytes = octet_length(content::text)
               where id in (select id from diagrams where stat_content_bytes is null limit :batch)""",
            {"batch": batch},
        )
        snapshots_done = await db.execute(
            """update snapshots
               set stat_database_type = nullif(content->>'databaseType', ''),
                   stat_database_edition = nullif(content->>'databaseEdition', ''),
                   stat_table_count = case when jsonb_typeof(content->'tables') = 'array'
                       then jsonb_array_length(content->'tables') else 0 end,
                   stat_relationship_count = case when jsonb_typeof(content->'relationships') = 'array'
                       then jsonb_array_length(content->'relationships') else 0 end,
                   stat_created_at = nullif(content->>'createdAt', ''),
                   stat_content_bytes = octet_length(content::text)
               where id in (select id from snapshots where stat_table_count is null limit :batch)""",
            {"batch": batch},
        )
        total += diagrams_done + snapshots_done
        if diagrams_done < batch and snapshots_done < batch:
            return total
    return total


def _setting(config: Any, name: str) -> Any:
    return config[name] if isinstance(config, Mapping) else getattr(config, name)


async def run_maintenance(db: Db, config: Any, now: datetime | None = None) -> dict[str, Any]:
    steps: dict[str, Callable[[], Awaitable[int]]] = {
        "sessions": lambda: purge_expired_sessions(db, now),
        "mfaChallenges": lambda: purge_expired_mfa_challenges(db, now),
        "locks": lambda: purge_expired_locks(db, now),
        "pokes": lambda: purge_old_pokes(db, now),
        "counters": lambda: purge_expired_counters(db, now),
        "viewers": lambda: purge_expired_viewers(db, now),
        "links": lambda: purge_dead_links(db, _setting(config, "dead_link_keep_days"), now),
        "audit": lambda: purge_audit_log(db, _setting(config, "audit_retention_days"), now),
        "snapshots": lambda: prune_snapshots(db, _setting(config, "snapshot_keep")),
        "driftReports": lambda: prune_drift_reports(db, _setting(config, "drift_report_keep")),
        "stats": lambda: fill_stored_stats(db),
    }
    removed: dict[str, Any] = {}
    failed: list[str] = []
    # one step failing must not skip the ones after it until the next hour
    for name, step in steps.items():
        try:
            removed[name] = await step()
        except Exception as err:
            removed[name] = 0
            failed.append(name)
            print(f'Maintenance step "{name}" failed:', safe_error(err), file=sys.stderr, flush=True)
    return {**removed, "failed": failed}


async def _run_if_alone(db: Db, config: Any) -> None:
    """One replica at a time: the others skip this hour's run, since the pruning scans whole tables and one pass does it all."""
    conn = await db.engine.connect()
    try:
        held = (await conn.execute(text("select pg_try_advisory_lock(:k)"), {"k": MAINTENANCE_LOCK})).scalar() is True
    except BaseException:
        await conn.invalidate()
        await conn.close()
        raise
    if not held:
        await conn.close()
        return
    try:
        await run_maintenance(db, config)
    finally:
        try:
            await conn.execute(text("select pg_advisory_unlock(:k)"), {"k": MAINTENANCE_LOCK})
            await conn.close()
        except Exception:
            await conn.invalidate()
            await conn.close()


def start_maintenance(db: Db, config: Any, interval_ms: int = 3_600_000) -> Callable[[], Awaitable[None]]:
    """Runs the clean-up now and then every `interval_ms`. The returned function stops it and waits for a run that is going."""
    current: asyncio.Task[None] | None = None

    async def guarded() -> None:
        try:
            await _run_if_alone(db, config)
        except Exception as err:
            print("Maintenance failed:", safe_error(err), file=sys.stderr, flush=True)

    def tick() -> None:
        nonlocal current
        if current is not None and not current.done():
            return
        current = asyncio.ensure_future(guarded())

    async def loop() -> None:
        while True:
            await asyncio.sleep(interval_ms / 1000)
            tick()

    tick()
    timer = asyncio.ensure_future(loop())

    async def stop() -> None:
        timer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await timer
        if current is not None:
            await current

    return stop
