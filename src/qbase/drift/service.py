"""Port of node-reference:server/src/drift/service.ts: comparing a diagram's working copy with the live database it was drawn from, and the
reports that come out of it."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from qbase.config import Config
from qbase.db.client import Db
from qbase.diagrams.summary import DIAGRAM_BYTES_SQL
from qbase.drift.webhook import open_webhook_url, post_json
from qbase.introspect.crypto_box import crypto_box_for
from qbase.introspect.filter import filter_metadata, safe_message
from qbase.introspect.net_guard import ForbiddenTargetError, LookupAll, resolve_allowed_target
from qbase.shared.drift import count_by_severity, drift_signature, rename_hints, to_drift_items, worst_severity
from qbase.shared.reconcile import reconcile
from qbase.shared.schema_desc import diagram_to_desc, metadata_to_desc

# An introspector factory is `async def factory(params, target) -> introspector` with `introspect(schemas=...)` and `close()`.
IntrospectorFactory = Callable[[dict[str, Any], dict[str, Any]], Awaitable[Any]]

# Diagrams with a check in progress in this process. It answers at once; the advisory lock below is what keeps two server
# processes from checking the same diagram at the same time.
_running: set[str] = set()

# Each check holds one pooled connection for its whole run (the advisory lock), so the number running at once is capped well
# below the pool size (default 10).
MAX_CONCURRENT_DRIFT_CHECKS = 3

# What a report says when the saved webhook cannot be opened.
UNREADABLE_WEBHOOK_NOTE = "not sent: the saved webhook could not be read (was the encryption key changed?)"

# Largest working copy a check compares, in bytes: the comparison runs on the event loop, so it has the cap the lint route has.
DRIFT_DIAGRAM_LIMIT = 5 * 1024 * 1024

_SUMMARY_COLUMNS = (
    'id::text as id, diagram_id::text as "diagramId", run_at as "runAt", status, trigger, counts, error, '
    'dismissed_at as "dismissedAt", webhook'
)
_REPORT_COLUMNS = f'{_SUMMARY_COLUMNS}, changes, rename_hints as "renameHints"'


async def hold_drift_lock(db: Db, diagram_id: str) -> Callable[[], Awaitable[None]] | None:
    """Takes a Postgres advisory lock on the diagram's drift check, on a connection held until the returned function is called
    (a crashed process drops it with its connection). None when another server process holds it."""
    name = f"drift:{diagram_id}"
    conn = await db.acquire()
    try:
        cursor = await db.run(conn, "select pg_try_advisory_lock(hashtextextended(:n, 0)) as ok", {"n": name})
        row = await cursor.fetchone()
        held = row is not None and row["ok"] is True
    except BaseException:
        await db.discard(conn)
        raise
    if not held:
        await db.release(conn)
        return None

    async def release() -> None:
        try:
            await db.run(conn, "select pg_advisory_unlock(hashtextextended(:n, 0))", {"n": name})
        except Exception:
            # a connection that may still hold the lock must not go back to the pool
            await db.discard(conn)
            return
        await db.release(conn)

    return release


def summarize_report(r: dict[str, Any]) -> dict[str, Any]:
    """Compact view of a report, used for lists and the diagram badge."""
    counts = r["counts"]
    return {
        "id": r["id"],
        "runAt": r["runAt"],
        "status": r["status"],
        "trigger": r["trigger"],
        "counts": counts,
        "worst": worst_severity([{"severity": s} for s in ("breaking", "warning", "info") if counts[s] > 0]),
        "error": r["error"],
        "dismissedAt": r["dismissedAt"],
        "webhook": r["webhook"],
    }


def present_report(r: dict[str, Any]) -> dict[str, Any]:
    return {**summarize_report(r), "changes": r["changes"], "renameHints": r["renameHints"]}


def badge_of(latest: dict[str, Any] | None) -> dict[str, Any] | None:
    """What the editor shows as a badge on the diagram."""
    if not latest or latest["status"] == "clean" or latest["dismissedAt"]:
        return None
    return {"status": latest["status"], "counts": latest["counts"], "reportId": latest["id"]}


async def latest_report_summary(db: Db, diagram_id: str) -> dict[str, Any] | None:
    """The latest report without its changes."""
    return await db.fetchrow(
        f"select {_SUMMARY_COLUMNS} from drift_reports where diagram_id = CAST(:d AS uuid) order by run_at desc limit 1",
        {"d": diagram_id},
    )


async def latest_report(db: Db, diagram_id: str) -> dict[str, Any] | None:
    return await db.fetchrow(
        f"select {_REPORT_COLUMNS} from drift_reports where diagram_id = CAST(:d AS uuid) order by run_at desc limit 1",
        {"d": diagram_id},
    )


async def reusable_report(
    db: Db, diagram_id: str, ttl_seconds: int, now: datetime | None = None
) -> dict[str, Any] | None:
    """The latest report, when it can stand in for a new check: it is recent enough, it found a result (a failure to reach the
    database is retried), and neither the diagram nor the drift settings changed after it ran. Editing a saved connection counts
    as a settings change. Changes made in the database itself are only seen once the report is older than `ttl_seconds`."""
    if ttl_seconds <= 0:
        return None
    now = now or datetime.now(UTC)
    latest = await latest_report(db, diagram_id)
    if latest is None or latest["status"] == "error" or (now - latest["runAt"]).total_seconds() >= ttl_seconds:
        return None
    diagram = await db.fetchrow("select updated_at from diagrams where id = CAST(:d AS uuid)", {"d": diagram_id})
    settings = await db.fetchrow(
        "select updated_at from drift_settings where diagram_id = CAST(:d AS uuid)", {"d": diagram_id}
    )
    if diagram is None or settings is None:
        return None
    # strictly before: a change in the same millisecond is not trusted to be older
    ran_at = latest["runAt"]

    def ms(d: datetime) -> datetime:
        return d.replace(microsecond=(d.microsecond // 1000) * 1000)

    return latest if ms(diagram["updated_at"]) < ms(ran_at) and ms(settings["updated_at"]) < ms(ran_at) else None


class DriftError(Exception):
    pass


async def _unavailable(_params: dict[str, Any], _target: dict[str, Any]) -> Any:
    raise RuntimeError("database introspection is not available in this server yet")


async def run_drift_check(
    db: Db,
    config: Config,
    diagram_id: str,
    *,
    factory: IntrospectorFactory | None = None,
    lookup: LookupAll | None = None,
    log: Any = None,
    now: datetime | None = None,
) -> dict[str, Any] | str:
    """Compares the diagram's working copy with the live database and stores a report. A failure to read the database is an
    error report, never drift. Answers why ("running" | "busy" | "not_configured" | "not_found"), instead of a report, when the
    check could not start."""
    factory = factory or _unavailable
    now = now or datetime.now(UTC)
    if diagram_id in _running:
        return "running"
    if len(_running) >= MAX_CONCURRENT_DRIFT_CHECKS:
        return "busy"
    _running.add(diagram_id)
    release = None
    try:
        release = await hold_drift_lock(db, diagram_id)
        if release is None:
            return "running"
        settings = await db.fetchrow(
            """select connection_id::text as connection_id, schemas, tables, source_keys, webhook_url
               from drift_settings where diagram_id = CAST(:d AS uuid)""",
            {"d": diagram_id},
        )
        if settings is None:
            return "not_configured"
        previous = await db.fetchrow(
            """select status, signature, dismissed_at from drift_reports where diagram_id = CAST(:d AS uuid)
               order by run_at desc limit 1""",
            {"d": diagram_id},
        )
        secrets: list[str] = []
        outcome: dict[str, Any]
        try:
            # the size first, so a diagram over the cap is never loaded
            sized = await db.fetchrow(
                f"select {DIAGRAM_BYTES_SQL} as size from diagrams d where d.id = CAST(:d AS uuid)", {"d": diagram_id}
            )
            if sized is None:
                return "not_found"
            if sized["size"] > DRIFT_DIAGRAM_LIMIT:
                raise DriftError(
                    f"The diagram is too large to compare (over {DRIFT_DIAGRAM_LIMIT // (1024 * 1024)} MB)."
                )
            diagram = await db.fetchrow("select content from diagrams where id = CAST(:d AS uuid)", {"d": diagram_id})
            if diagram is None:
                return "not_found"
            if not settings["connection_id"]:
                raise DriftError("No database connection is set for this diagram.")
            conn = await db.fetchrow(
                """select id::text as id, dialect, host, port, database, username, password_enc, ssl, trust_server_certificate
                   from saved_connections where id = CAST(:c AS uuid)""",
                {"c": settings["connection_id"]},
            )
            if conn is None:
                raise DriftError("The saved connection was deleted. Choose another one.")
            if not config.connection_key:
                raise DriftError("This server cannot read saved passwords (CONNECTION_KEY is not set).")
            password = crypto_box_for(config.connection_key).decrypt(conn["password_enc"], conn["id"])
            secrets = [password]
            params = {
                "dialect": conn["dialect"],
                "host": conn["host"],
                "port": conn["port"],
                "database": conn["database"],
                "user": conn["username"],
                "password": password,
                "ssl": conn["ssl"],
                "trust_server_certificate": conn["trust_server_certificate"],
            }
            target = await resolve_allowed_target(params["host"], config.introspect_allow_hosts, lookup)
            introspector = await factory(params, target)
            try:
                metadata = await introspector.introspect(schemas=settings["schemas"])
            finally:
                await introspector.close()
            metadata = filter_metadata(metadata, settings["tables"])
            # CPU work on a big schema: off the event loop, so other requests keep being answered
            changes = await asyncio.to_thread(
                lambda: reconcile(
                    diagram_to_desc(diagram["content"]),
                    metadata_to_desc(metadata),
                    {"sourceKeys": settings["source_keys"]},
                )
            )
            items = to_drift_items(changes["changes"])
            outcome = {
                "status": "clean" if not items else "drifted",
                "items": items,
                "hints": rename_hints(changes["possibleRenames"]),
            }
        except Exception as err:
            if isinstance(err, ForbiddenTargetError) and log is not None:
                # the reason names an address class: the log only, the report is fixed
                log.warn({"reason": str(err)}, "drift check target blocked")
            outcome = {
                "status": "error",
                "message": "database address not allowed"
                if isinstance(err, ForbiddenTargetError)
                else str(err)
                if isinstance(err, DriftError)
                else safe_message(err, secrets),
            }

        items = [] if outcome["status"] == "error" else outcome["items"]
        counts = count_by_severity(items)
        signature = f"error:{outcome['message']}" if outcome["status"] == "error" else drift_signature(items)
        same_as_before = (
            previous is not None and previous["status"] == outcome["status"] and previous["signature"] == signature
        )
        # a dismissed report stays dismissed until the drift actually changes
        dismissed_at = previous["dismissed_at"] if same_as_before and previous else None

        webhook_url = (
            open_webhook_url(
                crypto_box_for(config.secrets_key, "webhook") if config.secrets_key else None,
                diagram_id,
                settings["webhook_url"],
            )
            if settings["webhook_url"]
            else None
        )
        # there is a webhook, but it cannot be opened (the key changed, or the value is damaged): say so in the report
        unreadable_note = (
            UNREADABLE_WEBHOOK_NOTE
            if settings["webhook_url"] and not webhook_url and outcome["status"] != "clean" and not same_as_before
            else None
        )
        report = await db.fetchrow(
            f"""insert into drift_reports (diagram_id, run_at, status, trigger, changes, rename_hints, counts, error, signature,
                    dismissed_at, webhook)
                values (CAST(:d AS uuid), :at, CAST(:st AS drift_status), 'manual', CAST(:ch AS jsonb), CAST(:rh AS jsonb),
                    CAST(:ct AS jsonb), :err, :sig, :dis, :wh)
                returning {_REPORT_COLUMNS}""",
            {
                "d": diagram_id,
                "at": now,
                "st": outcome["status"],
                "ch": json.dumps(items, ensure_ascii=False),
                "rh": json.dumps([] if outcome["status"] == "error" else outcome["hints"], ensure_ascii=False),
                "ct": json.dumps(counts),
                "err": outcome["message"] if outcome["status"] == "error" else None,
                "sig": signature,
                "dis": dismissed_at,
                "wh": unreadable_note,
            },
        )
        assert report is not None

        if outcome["status"] != "clean" and not same_as_before and webhook_url:
            title_row = await db.fetchrow("select title from diagrams where id = CAST(:d AS uuid)", {"d": diagram_id})
            payload: dict[str, Any] = {
                "event": "qbase.drift",
                "diagramId": diagram_id,
                "diagramTitle": title_row["title"] if title_row else "",
                "status": outcome["status"],
                "counts": counts,
                **({"error": outcome["message"]} if outcome["status"] == "error" else {}),
                "changes": [
                    {"severity": i["severity"], "category": i["category"], "summary": i["summary"]} for i in items[:50]
                ],
                "at": now.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z",
            }
            result = await post_json(
                webhook_url,
                payload,
                allow=config.webhook_allow_hosts,
                lookup=lookup,
                on_failure=(lambda reason: log.warn({"reason": reason}, "drift webhook failed"))
                if log is not None
                else None,
            )
            # the report is already stored, so a failed insert cannot make the next check send this change again
            note = (
                f"sent ({result['status']})"
                if result["ok"]
                else f"failed: {result.get('error') or 'HTTP ' + str(result.get('status'))}"
            )
            await db.execute(
                "update drift_reports set webhook = :n where id = CAST(:i AS uuid)", {"n": note, "i": report["id"]}
            )
            report["webhook"] = note
        return report
    finally:
        _running.discard(diagram_id)
        if release is not None:
            await release()
