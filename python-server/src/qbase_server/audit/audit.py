"""Port of server/src/audit/audit.ts (the writing side): one audit row per action, and the rule for a failed insert.

Ids and names only in a row: never an email, a token or a password, because audit rows outlive the accounts they
mention. The table has a 1 KB limit per row."""

from __future__ import annotations

import json
import logging
from typing import Any

from qbase_server.db.client import Db, Tx
from qbase_server.lib.request_context import request_id
from qbase_server.lib.safe_error import safe_error

AUDIT_ACTIONS = [
    "user.register", "user.create", "user.update", "user.delete", "user.disable", "user.enable", "user.sign_out",
    "user.sign_in", "user.logout", "user.sign_in_failed", "user.password_check_failed", "user.locked",
    "user.password_change", "mfa.setup", "mfa.enable", "mfa.disable", "mfa.reset", "mfa.recovery_used",
    "mfa.recovery_renew", "mfa.failed", "project.create", "project.update", "project.delete", "project.member_set",
    "project.member_remove", "diagram.create", "diagram.update", "diagram.delete", "diagram.publish", "share.create",
    "share.update", "share.revoke", "share.regenerate", "connection.create", "connection.update", "connection.delete",
    "drift.configure", "drift.check", "drift.dismiss", "lint.configure", "introspect.run", "audit.export",
]  # fmt: skip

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
