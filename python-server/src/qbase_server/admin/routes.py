"""Port of server/src/admin/routes.ts: everything under /admin, which is admin-only (a non-admin gets a 404, not a 403).

This file holds the projects and their members so far; users, statistics, activity and the rest of the admin come in step
3.7."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from qbase_server.audit.audit import audit
from qbase_server.auth.hook import require_user
from qbase_server.auth.step_up import StepUpFields
from qbase_server.events import emit_link_changed
from qbase_server.lib.limits import MAX_UNPAGED_ROWS
from qbase_server.lib.paging import PagingQuery, contains_pattern, offset_of, page_of
from qbase_server.lib.pg_errors import is_foreign_key_violation, is_unique_violation
from qbase_server.lib.request_body import check, read_json
from qbase_server.lib.respond import ApiJSONResponse, fail, no_content, reply
from qbase_server.lib.validate import invalid, uuid_param
from qbase_server.projects.slug import slug_for
from qbase_shared.js import WHITESPACE

PROJECT_SORTS = ("name_asc", "name_desc", "created_desc", "created_asc")

# the ORDER BY of the project list; the id keeps rows with the same value in a fixed order across pages
_PROJECT_ORDER = {
    "name_asc": "p.name asc, p.id asc",
    "name_desc": "p.name desc, p.id desc",
    "created_desc": "p.created_at desc, p.id desc",
    "created_asc": "p.created_at asc, p.id asc",
}

_PROJECT_ROW = (
    'p.id::text as id, p.name, p.slug, p.description, p.created_by::text as "createdBy", p.created_at as "createdAt"'
)


def require_admin(request: Request) -> dict[str, Any]:
    """Everything under /admin is admin-only; non-admins get a 404, not a 403."""
    user = require_user(request)
    if not user["isAdmin"]:
        raise fail(404, {"error": "not_found"})
    return user


def _trimmed(value: Any, low: int, high: int) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip(WHITESPACE)
    if not low <= len(text) <= high:
        raise ValueError(f"Expected {low}..{high} characters")
    return text


class ProjectBody(BaseModel):
    model_config = ConfigDict(strict=True)
    name: str
    description: str = Field(default="")

    _n = field_validator("name", mode="before")(lambda v: _trimmed(v, 1, 100))
    _d = field_validator("description", mode="before")(lambda v: _trimmed(v, 0, 500))


class ProjectPatchBody(BaseModel):
    model_config = ConfigDict(strict=True)
    name: str | None = None
    description: str | None = None

    _n = field_validator("name", mode="before")(lambda v: _trimmed(v, 1, 100))
    _d = field_validator("description", mode="before")(lambda v: _trimmed(v, 0, 500))

    @model_validator(mode="before")
    @classmethod
    def _present(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in ("name", "description"):
                if key in data and data[key] is None:
                    raise ValueError(f"{key} must not be null")
        return data

    @model_validator(mode="after")
    def _something(self) -> ProjectPatchBody:
        if self.name is None and self.description is None:
            raise ValueError("nothing to update")
        return self


class RoleBody(BaseModel):
    model_config = ConfigDict(strict=True)
    role: str

    @field_validator("role")
    @classmethod
    def _role(cls, value: str) -> str:
        if value not in ("editor", "viewer"):
            raise ValueError("Invalid option: expected one of editor|viewer")
        return value


def admin_router() -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_admin)])

    # ---- projects ----

    # paged, searchable and sortable: q matches the project's name or web address; sort is the name (default) or the
    # creation date, either way round
    @router.get("/projects")
    async def list_projects(request: Request) -> ApiJSONResponse:
        db = request.app.db
        raw = dict(request.query_params)
        paging = check(PagingQuery, raw)
        sort = raw.get("sort", "name_asc")
        if sort not in PROJECT_SORTS:
            raise invalid("sort", "Invalid option: expected one of name_asc|name_desc|created_desc|created_asc")
        where = ""
        params: dict[str, Any] = {"limit": paging.limit, "offset": offset_of(paging)}
        if paging.q:
            where = "where (p.name ilike :pat or p.slug ilike :pat)"
            params["pat"] = contains_pattern(paging.q)
        total = await db.fetchval(f"select count(*)::int from projects p {where}", params)
        items = await db.fetch(
            f"""select {_PROJECT_ROW},
                    (select count(*)::int from project_members pm where pm.project_id = p.id) as members,
                    (select count(*)::int from diagrams d where d.project_id = p.id) as diagrams
                from projects p {where} order by {_PROJECT_ORDER[sort]} limit :limit offset :offset""",
            params,
        )
        return reply(200, page_of(items, int(total), paging))

    @router.post("/projects")
    async def create_project(request: Request) -> ApiJSONResponse:
        db = request.app.db
        body = check(ProjectBody, await read_json(request))
        # the name also becomes the project's URL (/Name/diagrams)
        slug = slug_for(body.name)
        if not slug["ok"]:
            raise fail(400, {"error": slug["error"]})
        taken = await db.fetchrow(
            "select id from projects where name = :n or lower(slug) = :s",
            {"n": body.name, "s": str(slug["slug"]).lower()},
        )
        if taken:
            raise fail(409, {"error": "name_taken"})
        try:
            p = await db.fetchrow(
                f"""insert into projects as p (name, slug, description, created_by)
                    values (:n, :s, :d, CAST(:u AS uuid)) returning {_PROJECT_ROW}""",
                {"n": body.name, "s": slug["slug"], "d": body.description, "u": request.state.user["id"]},
            )
        except Exception as err:
            if is_unique_violation(err):
                raise fail(409, {"error": "name_taken"}) from err
            raise
        assert p is not None
        await audit(
            db,
            user_id=request.state.user["id"],
            action="project.create",
            meta={"projectId": p["id"], "name": p["name"]},
        )
        return reply(201, {**p, "members": 0, "diagrams": 0})

    @router.patch("/projects/{id}")
    async def update_project(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        raw = await read_json(request)
        uuid_param(id)
        body = check(ProjectPatchBody, raw)
        sets: list[str] = []
        params: dict[str, Any] = {"i": id}
        if body.name is not None:
            slug = slug_for(body.name)
            if not slug["ok"]:
                raise fail(400, {"error": slug["error"]})
            clash = await db.fetchrow(
                "select id from projects where id <> CAST(:i AS uuid) and (name = :n or lower(slug) = :s)",
                {"i": id, "n": body.name, "s": str(slug["slug"]).lower()},
            )
            if clash:
                raise fail(409, {"error": "name_taken"})
            sets += ["name = :name", "slug = :slug"]
            params |= {"name": body.name, "slug": slug["slug"]}
        if body.description is not None:
            sets.append("description = :description")
            params["description"] = body.description
        try:
            p = await db.fetchrow(
                f"update projects p set {', '.join(sets)} where p.id = CAST(:i AS uuid) returning {_PROJECT_ROW}",
                params,
            )
        except Exception as err:
            if is_unique_violation(err):
                raise fail(409, {"error": "name_taken"}) from err
            raise
        if p is None:
            raise fail(404, {"error": "not_found"})
        await audit(
            db, user_id=request.state.user["id"], action="project.update", meta={"projectId": id, "name": p["name"]}
        )
        return reply(200, p)

    @router.delete("/projects/{id}")
    async def delete_project(id: str, request: Request) -> Response:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        # This removes every diagram in the project, with their snapshots and share links, and cannot be undone: the
        # admin's own password (and code) are asked for first, so a stolen session alone cannot do it.
        proof = check(StepUpFields, raw if raw is not None else {})
        answered = await request.app.step_up(request, user["id"], proof)
        if answered is not None:
            return answered  # type: ignore[no-any-return]
        # Everything inside goes with the project: diagrams, and through the foreign keys their locks, snapshots, share
        # links and drift data, plus memberships and saved connections. One transaction: all or nothing, with its audit
        # row. The project row is locked first, so a diagram created at the same moment either lands before the delete (and
        # goes with it) or finds the project gone and is refused.
        async with db.transaction() as tx:
            exists = await tx.fetchrow(
                "select id::text as id, name from projects where id = CAST(:i AS uuid) for update", {"i": id}
            )
            if exists is None:
                raise fail(404, {"error": "not_found"})
            # the links of those diagrams die with them: note which, so their open live streams can be told once the
            # delete is committed
            links = await tx.fetch(
                """select l.id::text as id from share_links l join diagrams d on d.id = l.diagram_id
                   where d.project_id = CAST(:i AS uuid)""",
                {"i": id},
            )
            gone = await tx.fetch("delete from diagrams where project_id = CAST(:i AS uuid) returning id", {"i": id})
            await tx.execute("delete from projects where id = CAST(:i AS uuid)", {"i": id})
            await audit(
                tx,
                user_id=user["id"],
                action="project.delete",
                # the project is gone, so keep its name for the log
                meta={"projectId": id, "name": exists["name"], "diagrams": len(gone)},
            )
        # tell the open share streams to look again: their links are gone
        for link in links:
            emit_link_changed(link["id"])
        return no_content()

    # ---- project membership: assign users and grant permission ----

    @router.get("/projects/{id}/members")
    async def list_members(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        if await db.fetchrow("select id from projects where id = CAST(:i AS uuid)", {"i": id}) is None:
            raise fail(404, {"error": "not_found"})
        rows = await db.fetch(
            """select u.id::text as "userId", u.email, pm.role from project_members pm join users u on u.id = pm.user_id
               where pm.project_id = CAST(:i AS uuid) order by u.email limit :n""",
            {"i": id, "n": MAX_UNPAGED_ROWS},
        )
        return reply(200, rows)

    # assign a user, or change their role if already assigned
    @router.put("/projects/{id}/members/{user_id}")
    async def set_member(id: str, user_id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        raw = await read_json(request)
        uuid_param(id)
        uuid_param(user_id, "userId")
        body = check(RoleBody, raw)
        project = await db.fetchrow("select id from projects where id = CAST(:i AS uuid)", {"i": id})
        user = await db.fetchrow("select id::text as id, email from users where id = CAST(:u AS uuid)", {"u": user_id})
        if project is None or user is None:
            raise fail(404, {"error": "not_found"})
        # the project or the user can be deleted between the check and the insert
        try:
            await db.execute(
                """insert into project_members (project_id, user_id, role) values (CAST(:i AS uuid), CAST(:u AS uuid), :r)
                   on conflict (project_id, user_id) do update set role = :r""",
                {"i": id, "u": user_id, "r": body.role},
            )
        except Exception as err:
            if is_foreign_key_violation(err):
                raise fail(404, {"error": "not_found"}) from err
            raise
        await audit(
            request.app.db,
            user_id=request.state.user["id"],
            action="project.member_set",
            meta={"projectId": id, "targetUserId": user_id, "role": body.role},
        )
        return reply(200, {"userId": user_id, "email": user["email"], "role": body.role})

    @router.delete("/projects/{id}/members/{user_id}")
    async def remove_member(id: str, user_id: str, request: Request) -> Response:
        db = request.app.db
        uuid_param(id)
        uuid_param(user_id, "userId")
        removed = await db.fetch(
            "delete from project_members where project_id = CAST(:i AS uuid) and user_id = CAST(:u AS uuid) returning user_id",
            {"i": id, "u": user_id},
        )
        if not removed:
            raise fail(404, {"error": "not_found"})
        await audit(
            db,
            user_id=request.state.user["id"],
            action="project.member_remove",
            meta={"projectId": id, "targetUserId": user_id},
        )
        return no_content()

    return router
