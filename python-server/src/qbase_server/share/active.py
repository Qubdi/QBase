"""Port of server/src/share/active.ts: whether a share link can be opened."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def active_link_sql(alias: str = "l") -> str:
    """Whether a link can be opened at all right now: not revoked, not expired, not switched off. The same rule as
    `link_status` applies to one link in code, written as SQL so a count over many links does not load them."""
    return f"({alias}.revoked_at is null and {alias}.access <> 'off' and ({alias}.expires_at is null or {alias}.expires_at > now()))"


def counted_link_sql(alias: str = "l") -> str:
    """Whether a link takes one of a diagram's active-link places: not revoked and not expired. A link switched off still
    counts, so turning it back on can never take a diagram past the cap."""
    return f"({alias}.revoked_at is null and ({alias}.expires_at is null or {alias}.expires_at > now()))"


def link_status(link: dict[str, Any], now: datetime | None = None) -> str:
    """What to call a link, for a list. A revoked link is revoked even if it also expired."""
    now = now or datetime.now(UTC)
    if link.get("revokedAt"):
        return "revoked"
    if link.get("expiresAt") and link["expiresAt"] <= now:
        return "expired"
    if link.get("access") == "off":
        return "off"
    return "active"
