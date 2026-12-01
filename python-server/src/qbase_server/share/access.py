"""Port of node-reference:server/src/share/access.ts: can this share link be used right now by this visitor?"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from qbase_server.db.client import Db
from qbase_server.share.tokens import hash_token, is_well_formed_token


@dataclass
class ShareLinkRow:
    id: str
    diagram_id: str
    token_hash: str
    token_enc: str | None
    access: str
    expires_at: datetime | None
    live: bool
    created_by: str | None
    created_at: datetime
    revoked_at: datetime | None


_LINK_COLUMNS = (
    "id::text as id, diagram_id::text as diagram_id, token_hash, token_enc, access, expires_at, live, "
    "created_by::text as created_by, created_at, revoked_at"
)


def row_of(record: dict[str, Any] | None) -> ShareLinkRow | None:
    return None if record is None else ShareLinkRow(**record)


def check_link_usable(
    link: ShareLinkRow | None, user: dict[str, Any] | None, now: datetime | None = None
) -> dict[str, Any]:
    """Pure decision: can this link be used right now by this visitor? {"ok": True, "link"} or {"ok": False, "reason":
    "not_found" | "login_required"}."""
    now = now or datetime.now(UTC)
    if link is None or link.revoked_at or (link.expires_at and link.expires_at <= now) or link.access == "off":
        return {"ok": False, "reason": "not_found"}
    if link.access == "signed_in" and not user:
        return {"ok": False, "reason": "login_required"}
    return {"ok": True, "link": link}


async def resolve_token(db: Db, token: str, user: dict[str, Any] | None) -> dict[str, Any]:
    if not is_well_formed_token(token):
        return {"ok": False, "reason": "not_found"}
    record = await db.fetchrow(
        f"select {_LINK_COLUMNS} from share_links where token_hash = :h", {"h": hash_token(token)}
    )
    return check_link_usable(row_of(record), user)


async def resolve_link_by_id(db: Db, link_id: str, user: dict[str, Any] | None) -> dict[str, Any]:
    record = await db.fetchrow(f"select {_LINK_COLUMNS} from share_links where id = CAST(:i AS uuid)", {"i": link_id})
    return check_link_usable(row_of(record), user)
