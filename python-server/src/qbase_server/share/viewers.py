"""Port of node-reference:server/src/share/viewers.ts: open live share streams, counted in the database so the caps hold across every server
process. A viewer is a row that its stream renews on each heartbeat; rows nobody renews stop counting when they expire."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from qbase_server.db.client import Db


@dataclass
class ViewerCaps:
    max_per_link: int
    max_per_ip: int
    # how long a row counts without being renewed
    ttl_ms: float


async def acquire_viewer(db: Db, link_id: str, ip: str, caps: ViewerCaps, now: datetime | None = None) -> str | None:
    """Takes a slot; the viewer's id, or None when the link or the address is full. Opens are rare next to everything else
    the database does, so one lock for all of them is simpler than a lock per link and address and cannot deadlock."""
    now = now or datetime.now(UTC)
    async with db.transaction() as tx:
        await tx.execute("select pg_advisory_xact_lock(hashtextextended('live_viewers', 0))")
        row = await tx.fetchrow(
            """select count(*) filter (where link_id = CAST(:l AS uuid))::int as per_link,
                      count(*) filter (where ip = :ip)::int as per_ip
               from live_viewers where expires_at > :now""",
            {"l": link_id, "ip": ip, "now": now},
        )
        assert row is not None
        if row["per_link"] >= caps.max_per_link or row["per_ip"] >= caps.max_per_ip:
            return None
        made = await tx.fetchrow(
            "insert into live_viewers (link_id, ip, expires_at) values (CAST(:l AS uuid), :ip, :exp) returning id::text as id",
            {"l": link_id, "ip": ip, "exp": now + timedelta(milliseconds=caps.ttl_ms)},
        )
        assert made is not None
        return str(made["id"])


async def renew_viewer(
    db: Db, viewer_id: str, link_id: str, ip: str, ttl_ms: float, now: datetime | None = None
) -> None:
    """Keeps a viewer counting. A row that was purged meanwhile is put back."""
    now = now or datetime.now(UTC)
    expires = now + timedelta(milliseconds=ttl_ms)
    await db.execute(
        """insert into live_viewers (id, link_id, ip, expires_at) values (CAST(:i AS uuid), CAST(:l AS uuid), :ip, :exp)
           on conflict (id) do update set expires_at = :exp""",
        {"i": viewer_id, "l": link_id, "ip": ip, "exp": expires},
    )


async def release_viewer(db: Db, viewer_id: str) -> None:
    """Gives the slot back."""
    await db.execute("delete from live_viewers where id = CAST(:i AS uuid)", {"i": viewer_id})


async def purge_expired_viewers(db: Db, now: datetime | None = None) -> int:
    """Deletes rows nobody renewed; they already stopped counting."""
    return await db.execute("delete from live_viewers where expires_at < :now", {"now": now or datetime.now(UTC)})
