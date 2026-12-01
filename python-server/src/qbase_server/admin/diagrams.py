"""Port of node-reference:server/src/admin/diagrams.ts: every diagram, and one diagram's share links, for the admin pages."""

from __future__ import annotations

from typing import Any

from pydantic import field_validator

from qbase_server.db.client import Db
from qbase_server.lib.paging import PagingFields, contains_pattern, offset_of, page_of
from qbase_server.lib.validate import _UUID
from qbase_server.share.active import active_link_sql, link_status

# the most links of one diagram shown at once; a diagram has a handful
MAX_LINKS_SHOWN = 100


class AdminDiagramsQuery(PagingFields):
    """`?page=&limit=&q=` (matches the title) and `?projectId=`."""

    projectId: str | None = None

    @field_validator("projectId")
    @classmethod
    def _uuid(cls, value: str | None) -> str | None:
        if value is not None and not _UUID.fullmatch(value):
            raise ValueError("Invalid UUID")
        return value


async def list_admin_diagrams(db: Db, q: AdminDiagramsQuery) -> dict[str, Any]:
    """One page of every diagram, most recently changed first, with what an admin wants to know about each: where it
    lives, who owns it, whether it is published, who is editing it and how many share links are open. `content` is a large
    document, so the page reads only the columns it shows; everything else comes from lookups for this page's diagrams."""
    where: list[str] = []
    params: dict[str, Any] = {"limit": q.limit, "offset": offset_of(q)}
    if q.q:
        where.append("d.title ilike :pat")
        params["pat"] = contains_pattern(q.q)
    if q.projectId:
        where.append("d.project_id = CAST(:pid AS uuid)")
        params["pid"] = q.projectId
    clause = "where " + " and ".join(where) if where else ""
    total = int(await db.fetchval(f"select count(*)::int from diagrams d {clause}", params))
    rows = await db.fetch(
        f"""
        select d.id::text as id, d.title, d.project_id::text as "projectId", d.owner_id::text as "ownerId",
               d.updated_at as "updatedAt",
               p.name as "projectName", p.slug as "projectSlug", o.email as "ownerEmail",
               (select max(s.version) from snapshots s where s.diagram_id = d.id) as "publishedVersion",
               lk.user_id::text as "lockUserId", le.email as "lockEmail",
               (select count(*)::int from share_links l where l.diagram_id = d.id and {active_link_sql("l")}) as "activeLinks"
        from diagrams d
        left join projects p on p.id = d.project_id
        left join users o on o.id = d.owner_id
        -- a lease nobody renewed is not someone editing
        left join diagram_locks lk on lk.diagram_id = d.id and lk.expires_at > now()
        left join users le on le.id = lk.user_id
        {clause}
        order by d.updated_at desc, d.id desc limit :limit offset :offset
        """,
        params,
    )
    items = [
        {
            "id": r["id"],
            "title": r["title"],
            "projectId": r["projectId"],
            "projectName": r["projectName"],
            "projectSlug": r["projectSlug"],
            "ownerId": r["ownerId"],
            "ownerEmail": r["ownerEmail"],
            "updatedAt": r["updatedAt"],
            "publishedVersion": r["publishedVersion"],
            "editingBy": {"userId": r["lockUserId"], "email": r["lockEmail"]} if r["lockUserId"] else None,
            "activeLinks": r["activeLinks"],
        }
        for r in rows
    ]
    return page_of(items, total, q)


async def list_diagram_links(db: Db, diagram_id: str) -> list[dict[str, Any]]:
    """A diagram's share links, newest first. Never the token or its hash: the address is shown once, to whoever made the
    link, and not stored."""
    rows = await db.fetch(
        """
        select l.id::text as id, l.access, l.live, l.expires_at as "expiresAt", l.created_at as "createdAt",
               l.revoked_at as "revokedAt", l.created_by::text as "createdById", u.email as "createdByEmail"
        from share_links l left join users u on u.id = l.created_by
        where l.diagram_id = CAST(:d AS uuid) order by l.created_at desc limit :n
        """,
        {"d": diagram_id, "n": MAX_LINKS_SHOWN},
    )
    return [{**r, "status": link_status(r)} for r in rows]
