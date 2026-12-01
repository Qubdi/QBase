"""Port of node-reference:server/src/diagrams/permissions.ts: who may do what. Access comes only from a diagram's project: admins are
owners of every project, everyone else gets the role an admin granted them there."""

from __future__ import annotations

from qbase_server.db.client import Db, Tx


def can_write(role: str) -> bool:
    return role in ("owner", "editor")


async def get_diagram_project(db: Db | Tx, diagram_id: str) -> str | None:
    """The project a diagram belongs to (every diagram has one)."""
    row = await db.fetchrow(
        "select project_id::text as project_id from diagrams where id = CAST(:id AS uuid)", {"id": diagram_id}
    )
    return None if row is None else str(row["project_id"])


async def get_role(db: Db | Tx, diagram_id: str, user_id: str) -> str | None:
    """Role of a user on a diagram: the diagram, the user and the membership in one round trip."""
    row = await db.fetchrow(
        """
        select u.is_admin, pm.role
        from diagrams d
        join users u on u.id = CAST(:u AS uuid)
        left join project_members pm on pm.project_id = d.project_id and pm.user_id = u.id
        where d.id = CAST(:d AS uuid)
        """,
        {"u": user_id, "d": diagram_id},
    )
    if row is None:
        return None
    return "owner" if row["is_admin"] else row["role"]


async def can_write_anywhere(db: Db | Tx, user_id: str) -> bool:
    """Whether a user may write in at least one project: an admin, or a member with the editor role somewhere."""
    user = await db.fetchrow("select is_admin from users where id = CAST(:u AS uuid)", {"u": user_id})
    if user is None:
        return False
    if user["is_admin"]:
        return True
    row = await db.fetchrow(
        "select project_id from project_members where user_id = CAST(:u AS uuid) and role = 'editor' limit 1",
        {"u": user_id},
    )
    return row is not None


async def get_project_role(db: Db | Tx, project_id: str, user_id: str) -> str | None:
    """Admins are owners of every project; others get their granted role."""
    row = await db.fetchrow(
        """
        select u.is_admin, pm.role from users u
        left join project_members pm on pm.project_id = CAST(:p AS uuid) and pm.user_id = u.id
        where u.id = CAST(:u AS uuid)
        """,
        {"p": project_id, "u": user_id},
    )
    if row is None:
        return None
    return "owner" if row["is_admin"] else row["role"]
