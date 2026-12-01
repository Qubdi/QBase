"""Port of node-reference:server/src/members/routes.ts: who can open a diagram, for people who can edit it. Access is granted per project
by an admin (see the /admin routes), so this is read-only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from qbase_server.auth.hook import require_user
from qbase_server.diagrams.permissions import can_write, get_diagram_project, get_role
from qbase_server.lib.limits import MAX_UNPAGED_ROWS
from qbase_server.lib.respond import fail
from qbase_server.lib.validate import uuid_param


def members_router() -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_user)])

    @router.get("/{id}/members")
    async def list_members(id: str, request: Request) -> list[dict[str, Any]]:
        db = request.app.db
        uuid_param(id)
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        # the list is every member's email: people who can edit see it, a viewer of a published copy does not
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        project_id = await get_diagram_project(db, id)
        if not project_id:
            raise fail(404, {"error": "not_found"})
        rows: list[dict[str, Any]] = await db.fetch(
            """select u.id::text as "userId", u.email, pm.role
               from project_members pm join users u on u.id = pm.user_id
               where pm.project_id = CAST(:p AS uuid) order by u.email limit :n""",
            {"p": project_id, "n": MAX_UNPAGED_ROWS},
        )
        return rows

    return router
