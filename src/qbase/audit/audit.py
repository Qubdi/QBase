"""Port of node-reference:server/src/audit/audit.ts (the writing side): one audit row per action, and the rule for a failed insert.

Ids and names only in a row: never an email, a token or a password, because audit rows outlive the accounts they
mention. The table has a 1 KB limit per row."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from qbase.db.client import Db, Tx
from qbase.lib.request_context import request_id
from qbase.lib.safe_error import safe_error

# Only actions the server writes. The local sign-up, lockout and authenticator actions went with the local sign-in
# (QAuth keeps them now); rows an older version wrote stay in the log and show on the Activity page, but are no longer
# a filter option or counted by the stats.
AUDIT_ACTIONS = [
    "user.create", "user.update", "user.delete", "user.disable", "user.enable", "user.sign_out",
    "user.sign_in", "user.logout", "user.password_check_failed",
    "user.password_change", "mfa.failed", "project.create", "project.update", "project.delete", "project.member_set",
    "project.member_remove", "diagram.create", "diagram.update", "diagram.delete", "diagram.publish", "share.create",
    "share.update", "share.revoke", "share.regenerate", "connection.create", "connection.update", "connection.delete",
    "drift.configure", "drift.check", "drift.dismiss", "lint.configure", "introspect.run", "audit.export",
]  # fmt: skip

# The Activity page's "what kind" filter. A group is every action that starts with its prefix (`user.`), so a new action lands
# in the right group by its name.
AUDIT_GROUPS: dict[str, tuple[str, ...]] = {
    "users": ("user.", "mfa."),
    # a saved connection belongs to a project
    "projects": ("project.", "connection."),
    "diagrams": ("diagram.",),
    "sharing": ("share.",),
    "checks": ("drift.", "lint.", "introspect."),
    # an admin took a copy of the log
    "exports": ("audit.",),
}
AUDIT_GROUP_NAMES = tuple(AUDIT_GROUPS)


def actions_in_group(group: str) -> list[str]:
    """The actions that belong to a group, for an `action in (...)` filter."""
    return [a for a in AUDIT_ACTIONS if any(a.startswith(prefix) for prefix in AUDIT_GROUPS[group])]


MAX_NAME_LENGTH = 100


def clean_meta(meta: dict[str, Any] | None) -> dict[str, Any] | None:
    """Drops unset fields and shortens the name; None when nothing is left."""
    if not meta:
        return None
    kept = {
        k: (v[:MAX_NAME_LENGTH] if k == "name" and isinstance(v, str) else v) for k, v in meta.items() if v is not None
    }
    return kept or None


async def audit(
    db: Db | Tx,
    *,
    user_id: str,
    action: str,
    diagram_id: str | None = None,
    meta: dict[str, Any] | None = None,
) -> None:
    """Writes one audit row. Inside a transaction (`Tx`) the row is part of the action, so a failed insert fails it and
    rolls the action back: the log is the point there. On the plain `db` the action is already done, so a failed insert
    is logged with the request id and the answer stays what the action earned, not a 500 for something that happened."""
    cleaned = clean_meta(meta)
    params = {
        "user_id": user_id,
        "action": action,
        "diagram_id": diagram_id,
        "meta": None if cleaned is None else json.dumps(cleaned),
    }
    query = (
        "insert into audit_log (user_id, action, diagram_id, meta) "
        "values (CAST(:user_id AS uuid), :action, CAST(:diagram_id AS uuid), CAST(:meta AS jsonb))"
    )
    if isinstance(db, Tx):
        await db.execute(query, params)
        return
    try:
        await db.execute(query, params)
    except Exception as err:
        rid = request_id.get()
        logging.error(f"Audit row lost ({action}){f' [request {rid}]' if rid else ''}: {safe_error(err)['message']}")


async def audit_diagram_save(db: Db, *, user_id: str, diagram_id: str, interval_minutes: int) -> None:
    """A save's `diagram.update` row, at most once every `interval_minutes` for one person and diagram: the editor saves
    every few seconds while someone types, and the log would otherwise grow by a row (and five index entries) for each.
    0 logs every save."""
    if interval_minutes == 0:
        await audit(db, user_id=user_id, action="diagram.update", diagram_id=diagram_id)
        return
    # look and write under one lock per person and diagram: two saves at the same moment would both find no recent row
    # and each write one
    try:
        async with db.transaction() as tx:
            await tx.execute(
                "select pg_advisory_xact_lock(hashtextextended(:k, 0))", {"k": f"audit-save:{user_id}:{diagram_id}"}
            )
            recent = await tx.fetchrow(
                """select id from audit_log where diagram_id = CAST(:d AS uuid) and user_id = CAST(:u AS uuid)
                   and action = 'diagram.update' and at > :cut limit 1""",
                {"d": diagram_id, "u": user_id, "cut": datetime.now(UTC) - timedelta(minutes=interval_minutes)},
            )
            if recent is None:
                await audit(tx, user_id=user_id, action="diagram.update", diagram_id=diagram_id)
    except Exception as err:
        # the save is already stored: its log row is not worth failing it for
        rid = request_id.get()
        logging.error(
            f"Audit row lost (diagram.update){f' [request {rid}]' if rid else ''}: {safe_error(err)['message']}"
        )


async def audit_many(db: Db | Tx, entries: list[dict[str, Any]]) -> None:
    """Several rows in one statement, for an action done to many things at once. Each entry has `user_id` and `action`,
    and may have `diagram_id` and `meta`."""
    if not entries:
        return
    query = """
        insert into audit_log (user_id, action, diagram_id, meta)
        select CAST(t.u AS uuid), t.a, CAST(t.d AS uuid), CAST(t.m AS jsonb)
        from unnest(CAST(:us AS text[]), CAST(:acts AS text[]), CAST(:ds AS text[]), CAST(:ms AS text[])) as t(u, a, d, m)
    """
    params = {
        "us": [e["user_id"] for e in entries],
        "acts": [e["action"] for e in entries],
        "ds": [e.get("diagram_id") for e in entries],
        "ms": [None if (m := clean_meta(e.get("meta"))) is None else json.dumps(m) for e in entries],
    }
    if isinstance(db, Tx):
        await db.execute(query, params)
        return
    try:
        await db.execute(query, params)
    except Exception as err:
        rid = request_id.get()
        logging.error(
            f"Audit row lost ({entries[0]['action']} x{len(entries)}){f' [request {rid}]' if rid else ''}: {safe_error(err)['message']}"
        )
