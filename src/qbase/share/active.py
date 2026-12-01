"""Port of node-reference:server/src/share/active.ts: whether a share link can be opened."""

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


def _field(link: Any, snake: str, camel: str) -> Any:
    if isinstance(link, dict):
        return link.get(camel, link.get(snake))
    return getattr(link, snake, None)


def link_status(link: Any, now: datetime | None = None) -> str:
    """What to call a link, for a list (a row dict with camelCase keys, or an object with snake_case attributes). A revoked
    link is revoked even if it also expired; the instant of expiry already counts as expired."""
    now = now or datetime.now(UTC)
    if _field(link, "revoked_at", "revokedAt"):
        return "revoked"
    expires = _field(link, "expires_at", "expiresAt")
    if expires and expires <= now:
        return "expired"
    if _field(link, "access", "access") == "off":
        return "off"
    return "active"
