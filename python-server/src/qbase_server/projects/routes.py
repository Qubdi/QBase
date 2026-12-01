"""Port of node-reference:server/src/projects/routes.ts: the projects the signed-in user can work in. Admins see every project."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request

from qbase_server.auth.hook import require_user
from qbase_server.diagrams.permissions import get_project_role
from qbase_server.lib.paging import PagingQuery, contains_pattern, offset_of, page_of
from qbase_server.lib.request_body import check
from qbase_server.lib.respond import fail
from qbase_server.lib.validate import UUID_SHAPE, text_param

_COLUMNS = """p.id::text as id, p.name, p.slug, p.description,
    (select count(*)::int from diagrams d where d.project_id = p.id) as "diagramCount\""""


def projects_router() -> APIRouter:
    # every route here needs someone signed in
    router = APIRouter(dependencies=[Depends(require_user)])

    # paged and searchable; non-admins only ever get their own projects
    @router.get("")
    async def list_projects(request: Request) -> dict[str, Any]:
        db = request.app.db
        user = request.state.user
        paging = check(PagingQuery, dict(request.query_params))
        search = ""
        params: dict[str, Any] = {"limit": paging.limit, "offset": offset_of(paging)}
        if paging.q:
            search = "(p.name ilike :pat or p.slug ilike :pat)"
            params["pat"] = contains_pattern(paging.q)
        if user["isAdmin"]:
            where = f"where {search}" if search else ""
            total = await db.fetchval(f"select count(*)::int from projects p {where}", params)
            rows = await db.fetch(
                f"select {_COLUMNS} from projects p {where} order by p.name, p.id limit :limit offset :offset", params
            )
            return page_of([{**r, "role": "owner"} for r in rows], int(total), paging)
        params["u"] = user["id"]
        where = "where pm.user_id = CAST(:u AS uuid)" + (f" and {search}" if search else "")
        total = await db.fetchval(
            f"select count(*)::int from project_members pm join projects p on p.id = pm.project_id {where}", params
        )
        rows = await db.fetch(
            f"""select {_COLUMNS}, pm.role from project_members pm join projects p on p.id = pm.project_id
                {where} order by p.name, p.id limit :limit offset :offset""",
            params,
        )
        return page_of(rows, int(total), paging)

    # one project by id or by its web address; 404 unless the user may see it
    @router.get("/{ref}")
    async def get_project(ref: str, request: Request) -> dict[str, Any]:
        db = request.app.db
        text_param(ref, "ref")
        project = None
        if UUID_SHAPE.fullmatch(ref):
            project = await db.fetchrow(
                f"select {_COLUMNS} from projects p where p.id = CAST(:ref AS uuid)", {"ref": ref}
            )
        if project is None:
            project = await db.fetchrow(
                f"select {_COLUMNS} from projects p where lower(p.slug) = :ref", {"ref": ref.lower()}
            )
        role = await get_project_role(db, project["id"], request.state.user["id"]) if project else None
        if project is None or not role:
            raise fail(404, {"error": "not_found"})
        return {**project, "role": role}

    return router
