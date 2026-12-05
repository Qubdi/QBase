"""Port of node-reference:server/src/admin/routes.ts: everything under /admin, which is admin-only (a non-admin gets a 404, not a 403).

This file holds the projects and their members so far; users, statistics, activity and the rest of the admin come in step
3.7."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from qbase.admin.diagrams import AdminDiagramsQuery, list_admin_diagrams, list_diagram_links
from qbase.admin.stats import admin_stats, valid_zone
from qbase.audit.activity import ActivityQuery, list_activity
from qbase.audit.audit import audit, audit_many
from qbase.audit.export import export_activity_csv, export_filters
from qbase.auth.hook import require_user
from qbase.auth.qauth import QauthError
from qbase.auth.qauth_session import qauth_access_for, reply_for_qauth_error
from qbase.auth.sessions import destroy_other_sessions, is_secure_request, session_token_of
from qbase.auth.step_up import StepUpFields
from qbase.db.client import Db, Tx
from qbase.events import emit_link_changed
from qbase.lib.limits import MAX_UNPAGED_ROWS
from qbase.lib.paging import PagingQuery, contains_pattern, offset_of, page_of
from qbase.lib.pg_errors import is_foreign_key_violation, is_unique_violation
from qbase.lib.request_body import check, read_json
from qbase.lib.respond import ApiJSONResponse, fail, iso, no_content, reply
from qbase.lib.validate import invalid, uuid_param
from qbase.projects.slug import slug_for
from qbase.shared.js import WHITESPACE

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


class CreateUserBody(StepUpFields):
    model_config = ConfigDict(strict=True)
    email: str
    password: str = Field(max_length=200)
    isAdmin: bool = False

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        text = value.strip(WHITESPACE).lower()
        if not 3 <= len(text) <= 254 or "@" not in text:
            raise ValueError("Invalid email address")
        return text


class UpdateUserBody(StepUpFields):
    model_config = ConfigDict(strict=True)
    password: str | None = Field(default=None, max_length=200)
    isAdmin: bool | None = None
    isActive: bool | None = None

    @model_validator(mode="before")
    @classmethod
    def _present(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in ("password", "isAdmin", "isActive", "adminPassword", "adminCode"):
                if key in data and data[key] is None:
                    raise ValueError(f"{key} must not be null")
        return data

    @model_validator(mode="after")
    def _something(self) -> UpdateUserBody:
        if self.password is None and self.isAdmin is None and self.isActive is None:
            raise ValueError("nothing to update")
        return self


class BulkUsersBody(BaseModel):
    model_config = ConfigDict(strict=True)
    action: str
    ids: list[str] = Field(min_length=1, max_length=100)

    @field_validator("action")
    @classmethod
    def _action(cls, value: str) -> str:
        if value not in ("enable", "disable", "delete"):
            raise ValueError("Invalid option: expected one of enable|disable|delete")
        return value

    @field_validator("ids")
    @classmethod
    def _ids(cls, value: list[str]) -> list[str]:
        for item in value:
            uuid_param(item, "ids")
        return value


BULK_AUDIT_ACTION = {"enable": "user.enable", "disable": "user.disable", "delete": "user.delete"}

# Same number on every call: all changes to who is an admin queue behind it.
ADMIN_SET_LOCK = 748_201


@asynccontextmanager
async def with_admin_set_lock(db: Db) -> AsyncIterator[Tx]:
    """A transaction that holds the admin-set lock until it commits, so "is there another admin left?" cannot be answered by
    one request while another is removing that admin."""
    async with db.transaction() as tx:
        await tx.execute("select pg_advisory_xact_lock(:k)", {"k": ADMIN_SET_LOCK})
        yield tx


async def revoke_links_of(tx: Tx, user_ids: list[str]) -> list[str]:
    """Revokes the live share links the accounts made, and returns their ids so the caller can tell the viewers once the
    change is committed. A link outlives the account's sessions otherwise: it keeps serving a diagram for someone the admin
    has just cut off."""
    rows = await tx.fetch(
        """update share_links set revoked_at = now(), token_enc = null
           where created_by = any(CAST(:ids AS uuid[])) and revoked_at is null returning id::text as id""",
        {"ids": user_ids},
    )
    return [r["id"] for r in rows]


async def remove_users(tx: Tx, ids: list[str], heir_id: str) -> list[str]:
    """Deletes accounts. Their diagrams do not go with them (owner_id would cascade): the team keeps them, owned by
    `heir_id`."""
    # Lock the accounts first. A diagram the user creates while this runs inserts a row that points at the user, which waits
    # for this lock, and then the reassignment below sees it; without the lock it would appear after the reassignment and be
    # cascade-deleted with the account. Ordered, so two deletions of overlapping sets cannot lock in opposite orders.
    await tx.fetch("select id from users where id = any(CAST(:ids AS uuid[])) order by id for update", {"ids": ids})
    await tx.execute(
        "update diagrams set owner_id = CAST(:h AS uuid) where owner_id = any(CAST(:ids AS uuid[]))",
        {"h": heir_id, "ids": ids},
    )
    # before the delete: the links' created_by is cleared with the account
    revoked = await revoke_links_of(tx, ids)
    await tx.execute("delete from sessions where user_id = any(CAST(:ids AS uuid[]))", {"ids": ids})
    await tx.execute("delete from users where id = any(CAST(:ids AS uuid[]))", {"ids": ids})
    return revoked


async def other_active_admins(tx: Tx, except_id: str) -> int:
    return int(
        await tx.fetchval(
            "select count(*)::int from users where is_admin and is_active and id <> CAST(:i AS uuid)", {"i": except_id}
        )
    )


def admin_router() -> APIRouter:
    router = APIRouter(dependencies=[Depends(require_admin)])

    # ---- overview ----

    # the figures on the Overview; ?tz=Asia/Tbilisi makes a "day" the viewer's own
    @router.get("/stats")
    async def stats(request: Request) -> ApiJSONResponse:
        zone = request.query_params.get("tz", "UTC")
        if not valid_zone(zone):
            raise invalid("tz", "not a time zone")
        return reply(200, await admin_stats(request.app.db, zone, request.app.config.session_idle_days * 86_400))

    # ---- audit log ----

    # newest first, a page at a time: ?limit=&cursor= (the nextCursor of the previous page), filtered with
    # ?group=&action=&userId=&diagramId=&from=&to=&saves=
    @router.get("/audit")
    async def audit_list(request: Request) -> ApiJSONResponse:
        q = check(ActivityQuery, dict(request.query_params))
        return reply(200, await list_activity(request.app.db, q.query()))

    # the same filters as the list, as a CSV file (newest first, at most EXPORT_MAX_ROWS rows). An admin taking a copy of
    # who did what is itself logged.
    @router.get("/audit/export")
    async def audit_export(request: Request) -> Response:
        db = request.app.db
        filters = check(ActivityQuery, dict(request.query_params)).query()
        filters.pop("limit")
        filters.pop("cursor")
        result = await export_activity_csv(db, filters)
        used = export_filters(filters)
        await audit(
            db,
            user_id=request.state.user["id"],
            action="audit.export",
            meta={"rows": result.rows, **({"filters": used} if used else {})},
        )
        day = datetime.now(UTC).strftime("%Y-%m-%d")
        return Response(
            result.csv.encode("utf-8"),
            headers={
                "content-type": "text/csv; charset=utf-8",
                "content-disposition": f'attachment; filename="qbase-activity-{day}.csv"',
                "cache-control": "no-store",
                "x-row-count": str(result.rows),
                "x-truncated": "true" if result.truncated else "false",
            },
        )

    # ---- users ----

    # paged and searchable: ?page=1&limit=10&q=ann (q matches the email)
    @router.get("/users")
    async def list_users(request: Request) -> ApiJSONResponse:
        db = request.app.db
        raw = dict(request.query_params)
        paging = check(PagingQuery, raw)
        status = raw.get("status")
        if status is not None and status not in ("active", "disabled"):
            raise invalid("status", "Invalid option: expected one of active|disabled")
        where: list[str] = []
        params: dict[str, Any] = {"limit": paging.limit, "offset": offset_of(paging)}
        if paging.q:
            where.append("u.email ilike :pat")
            params["pat"] = contains_pattern(paging.q)
        if status:
            where.append("u.is_active = :active")
            params["active"] = status == "active"
        clause = "where " + " and ".join(where) if where else ""
        total = int(await db.fetchval(f"select count(*)::int from users u {clause}", params))
        items = await db.fetch(
            f"""select u.id::text as id, u.email, u.is_admin as "isAdmin", u.is_active as "isActive",
                       u.created_at as "createdAt", u.last_login_at as "lastLoginAt", false as "mfaEnabled",
                       (select count(*)::int from project_members pm where pm.user_id = u.id) as projects
                from users u {clause} order by u.created_at, u.id limit :limit offset :offset""",
            params,
        )
        # who is signed in right now, for this page only: one lookup on sessions_user_idx, not a join that every row pays for
        live = (
            await db.fetch(
                """select user_id::text as user_id, last_seen_at from sessions
                   where user_id = any(CAST(:ids AS uuid[])) and expires_at > now()
                   and (CAST(:idle AS integer) <= 0 or last_seen_at > now() - make_interval(secs => CAST(:idle AS integer)))""",
                {"ids": [u["id"] for u in items], "idle": request.app.config.session_idle_days * 86_400},
            )
            if items
            else []
        )
        last_active: dict[str, Any] = {}
        for s in live:
            known = last_active.get(s["user_id"])
            if known is None or s["last_seen_at"] > known:
                last_active[s["user_id"]] = s["last_seen_at"]
        # null: not signed in (no live session)
        return reply(200, page_of([{**u, "lastActiveAt": last_active.get(u["id"])} for u in items], total, paging))

    @router.post("/users")
    async def create_user(request: Request) -> ApiJSONResponse:
        """Makes the person at QAuth, as the signed-in administrator (an invitation to QBase's pool, used at once with the
        email and password given), then their QBase account. The password is QAuth's: QBase keeps none. QAuth wants the
        administrator's own password for it (their QAuth sign-in must have stepped up recently)."""
        app = request.app
        db = app.db
        me = request.state.user
        body = check(CreateUserBody, await read_json(request))
        email = body.email
        if body.isAdmin or body.adminPassword:
            answered = await app.step_up(request, me["id"], body)
            if answered is not None:
                return answered  # type: ignore[no-any-return]
        try:
            access = getattr(request.state, "qauth_access", None)
            if access is None:
                token = session_token_of(
                    request.cookies, is_secure_request(request.state.protocol, app.config.cookie_secure)
                )
                fresh = await qauth_access_for(db, app.config, app.qauth, token) if token else None
                if not fresh:
                    raise fail(401, {"error": "unauthorized"})
                access = fresh["accessToken"]
            invitation = await app.qauth.invite_person(access)
            person = await app.qauth.register_person(invitation, email, body.password)
        except QauthError as err:
            if err.code == "step_up_required":
                raise fail(403, {"error": "step_up_required"}) from err
            if err.status == 403:
                # not an administrator of QBase's pool at QAuth (a role given here in QBase does not count there)
                raise fail(403, {"error": "qauth_forbidden"}) from err
            if err.status == 422:
                extra = {"rules": err.extra["rules"]} if err.extra and "rules" in err.extra else {}
                raise fail(400, {"error": "weak_password" if "password" in err.code else err.code, **extra}) from err
            if err.status in (400, 409):
                raise fail(409, {"error": "account_exists"}) from err
            return reply_for_qauth_error(err)  # type: ignore[return-value]
        try:
            created = await db.fetchrow(
                """insert into users (email, password_hash, qauth_sub, is_admin) values (:e, NULL, :sub, :admin)
                   returning id::text as id, email, is_admin as "isAdmin", is_active as "isActive",
                             created_at as "createdAt", last_login_at as "lastLoginAt" """,
                {"e": person["email"], "sub": person["id"], "admin": body.isAdmin},
            )
        except Exception as err:
            if is_unique_violation(err):
                raise fail(409, {"error": "account_exists"}) from err
            raise
        assert created is not None
        await audit(
            db,
            user_id=me["id"],
            action="user.create",
            meta={"targetUserId": created["id"], "isAdmin": body.isAdmin},
        )
        return reply(201, {**created, "mfaEnabled": False, "projects": 0, "lastActiveAt": None})

    @router.patch("/users/{id}")
    async def update_user(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        me = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        body = check(UpdateUserBody, raw)
        if body.isActive is False and id == me["id"]:
            raise fail(400, {"error": "cannot_disable_self"})
        # An admin's own password changes only through /auth/change-password, which asks for the current password (and the
        # 2FA code). Here a stolen admin session could set a new one with nothing else.
        if body.password is not None and id == me["id"]:
            raise fail(400, {"error": "use_change_password"})
        # Giving someone administrator rights needs this admin's own password (and code): a stolen session alone must not
        # be able to make itself a second way in.
        if body.isAdmin is True:
            answered = await request.app.step_up(request, me["id"], body)
            if answered is not None:
                return answered  # type: ignore[no-any-return]
        if body.password is not None:
            # a lost password is reset at QAuth, not here
            raise fail(409, {"error": "managed_by_qauth"})
        # the check and the write happen under one lock, so two admins demoting each other at once cannot leave nobody
        async with with_admin_set_lock(db) as tx:
            target = await tx.fetchrow(
                'select id::text as id, is_admin as "isAdmin", is_active as "isActive" from users where id = CAST(:i AS uuid)',
                {"i": id},
            )
            if target is None:
                raise fail(404, {"error": "not_found"})
            # there must always be an admin who can still sign in
            loses_admin_access = (
                target["isAdmin"] and target["isActive"] and (body.isAdmin is False or body.isActive is False)
            )
            if loses_admin_access and await other_active_admins(tx, id) < 1:
                raise fail(400, {"error": "last_admin"})
            sets: list[str] = []
            params: dict[str, Any] = {"i": id}
            if body.isAdmin is not None:
                sets.append("is_admin = :a")
                params["a"] = body.isAdmin
            if body.isActive is not None:
                sets.append("is_active = :b")
                params["b"] = body.isActive
            await tx.execute(f"update users set {', '.join(sets)} where id = CAST(:i AS uuid)", params)
            revoked_links = await revoke_links_of(tx, [id]) if body.isActive is False and target["isActive"] else []
            # a disabled account ends every session: in the same transaction, so the change never stands without it
            if body.isActive is False:
                await destroy_other_sessions(tx, id, None)
        for link_id in revoked_links:
            emit_link_changed(link_id)
        status_changed = body.isActive is not None and body.isActive != target["isActive"]
        # what this request actually changed
        changed: list[str] = []
        if body.isAdmin is not None and body.isAdmin != target["isAdmin"]:
            changed.append("isAdmin")
        if status_changed:
            changed.append("isActive")
        await audit(
            db,
            user_id=me["id"],
            action=("user.enable" if body.isActive else "user.disable") if status_changed else "user.update",
            meta={
                "targetUserId": id,
                "changed": changed,
                **({"isAdmin": body.isAdmin} if "isAdmin" in changed else {}),
            },
        )
        return reply(
            200,
            {
                "id": id,
                "isAdmin": target["isAdmin"] if body.isAdmin is None else body.isAdmin,
                "isActive": target["isActive"] if body.isActive is None else body.isActive,
            },
        )

    @router.delete("/users/{id}")
    async def delete_user(id: str, request: Request) -> Response:
        db = request.app.db
        me = request.state.user
        uuid_param(id)
        if id == me["id"]:
            raise fail(400, {"error": "cannot_delete_self"})
        async with with_admin_set_lock(db) as tx:
            target = await tx.fetchrow(
                'select is_admin as "isAdmin", is_active as "isActive" from users where id = CAST(:i AS uuid)',
                {"i": id},
            )
            if target is None:
                raise fail(404, {"error": "not_found"})
            # two admins deleting each other at once must not leave nobody
            if target["isAdmin"] and target["isActive"] and await other_active_admins(tx, id) < 1:
                raise fail(400, {"error": "last_admin"})
            revoked_links = await remove_users(tx, [id], me["id"])
            # in the same transaction: no account is gone without its row
            await audit(tx, user_id=me["id"], action="user.delete", meta={"targetUserId": id})
        for link_id in revoked_links:
            emit_link_changed(link_id)
        return no_content()

    # Enable, disable or delete several accounts in one request. All or nothing, under the same lock as the single-account
    # routes: a request that would leave no admin who can sign in, or that includes the caller in a disable or delete,
    # changes nothing and says why. An account that is already in the wanted state, or no longer exists, is counted as
    # unchanged and gets no audit row.
    @router.post("/users/bulk")
    async def bulk_users(request: Request) -> ApiJSONResponse:
        db = request.app.db
        body = check(BulkUsersBody, await read_json(request))
        ids = list(dict.fromkeys(body.ids))
        me = request.state.user["id"]
        # enabling yourself changes nothing, so only the actions that take access away refuse
        if body.action != "enable" and me in ids:
            raise fail(400, {"error": "cannot_delete_self" if body.action == "delete" else "cannot_disable_self"})
        revoked_links: list[str] = []
        changed_ids: list[str] = []
        async with with_admin_set_lock(db) as tx:
            found = await tx.fetch(
                'select id::text as id, is_admin as "isAdmin", is_active as "isActive" from users where id = any(CAST(:ids AS uuid[]))',
                {"ids": ids},
            )
            changing = [
                u
                for u in found
                if (
                    not u["isActive"]
                    if body.action == "enable"
                    else u["isActive"]
                    if body.action == "disable"
                    else True
                )
            ]
            changed_ids = [u["id"] for u in changing]
            if changed_ids:
                # admins who can sign in are lost to a disable or a delete; someone else must remain
                if body.action != "enable" and any(u["isAdmin"] and u["isActive"] for u in changing):
                    remaining = await tx.fetchval(
                        "select count(*)::int from users where is_admin and is_active and not (id = any(CAST(:ids AS uuid[])))",
                        {"ids": changed_ids},
                    )
                    if remaining < 1:
                        raise fail(400, {"error": "last_admin"})
                if body.action == "enable":
                    await tx.execute(
                        "update users set is_active = true where id = any(CAST(:ids AS uuid[]))", {"ids": changed_ids}
                    )
                elif body.action == "disable":
                    await tx.execute(
                        "update users set is_active = false where id = any(CAST(:ids AS uuid[]))", {"ids": changed_ids}
                    )
                    # a disabled account ends every session, and lets go of the diagrams it was editing
                    await tx.execute(
                        "delete from sessions where user_id = any(CAST(:ids AS uuid[]))", {"ids": changed_ids}
                    )
                    await tx.execute(
                        "delete from diagram_locks where user_id = any(CAST(:ids AS uuid[]))", {"ids": changed_ids}
                    )
                    revoked_links = await revoke_links_of(tx, changed_ids)
                else:
                    revoked_links = await remove_users(tx, changed_ids, me)
                # in the same transaction: no account changes without its rows
                await audit_many(
                    tx,
                    [
                        {"user_id": me, "action": BULK_AUDIT_ACTION[body.action], "meta": {"targetUserId": target}}
                        for target in changed_ids
                    ],
                )
        for link_id in revoked_links:
            emit_link_changed(link_id)
        return reply(200, {"changed": len(changed_ids), "unchanged": len(ids) - len(changed_ids)})

    # ---- a user's sessions ----

    # what the admin may see of a session: when, and from which browser. Never its id, which is the hash of the cookie.
    @router.get("/users/{id}/sessions")
    async def user_sessions(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        if await db.fetchrow("select id from users where id = CAST(:i AS uuid)", {"i": id}) is None:
            raise fail(404, {"error": "not_found"})
        rows = await db.fetch(
            """select created_at as "createdAt", last_seen_at as "lastSeenAt", expires_at as "expiresAt", user_agent as "userAgent"
               from sessions where user_id = CAST(:i AS uuid) and expires_at > now()
                 and (CAST(:idle AS integer) <= 0 or last_seen_at > now() - make_interval(secs => CAST(:idle AS integer)))
               order by created_at desc""",
            {"i": id, "idle": request.app.config.session_idle_days * 86_400},
        )
        return reply(200, rows)

    # "sign out everywhere". Your own session is the one you use: leave with the ordinary sign out.
    @router.delete("/users/{id}/sessions")
    async def sign_out_user(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        if id == request.state.user["id"]:
            raise fail(400, {"error": "cannot_sign_out_self"})
        if await db.fetchrow("select id from users where id = CAST(:i AS uuid)", {"i": id}) is None:
            raise fail(404, {"error": "not_found"})
        signed_out = await destroy_other_sessions(db, id, None)
        # signing out someone who was not signed in is not an event
        if signed_out > 0:
            await audit(db, user_id=request.state.user["id"], action="user.sign_out", meta={"targetUserId": id})
        return reply(200, {"signedOut": signed_out})

    # ---- diagrams and their share links ----

    # paged: ?page=&limit=&q= (matches the title) &projectId=
    @router.get("/diagrams")
    async def list_diagrams(request: Request) -> ApiJSONResponse:
        return reply(
            200, await list_admin_diagrams(request.app.db, check(AdminDiagramsQuery, dict(request.query_params)))
        )

    @router.get("/diagrams/{id}/share-links")
    async def diagram_links(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        if await db.fetchrow("select id from diagrams where id = CAST(:i AS uuid)", {"i": id}) is None:
            raise fail(404, {"error": "not_found"})
        return reply(200, await list_diagram_links(db, id))

    # Ends a link at once, including for anyone watching it live. An admin does not have to be a member of the project to
    # do this: a leaked link is exactly when the owner may not be around.
    @router.delete("/diagrams/{id}/share-links/{link_id}")
    async def revoke_link(id: str, link_id: str, request: Request) -> Response:
        db = request.app.db
        uuid_param(id)
        uuid_param(link_id, "linkId")
        link = await db.fetchrow(
            """select id, access, created_at as "createdAt" from share_links
               where id = CAST(:l AS uuid) and diagram_id = CAST(:d AS uuid)""",
            {"l": link_id, "d": id},
        )
        if link is None:
            raise fail(404, {"error": "not_found"})
        # only the request that really revokes it records it: two admins revoking at once leave one row
        revoked = await db.fetch(
            "update share_links set revoked_at = now(), token_enc = null where id = CAST(:l AS uuid) and revoked_at is null returning id",
            {"l": link_id},
        )
        # cut the viewers off first: a log row that fails must not leave them connected
        emit_link_changed(link_id)
        if revoked:
            await audit(
                db,
                user_id=request.state.user["id"],
                action="share.revoke",
                diagram_id=id,
                meta={"linkId": link_id, "access": link["access"], "madeAt": iso(link["createdAt"])},
            )
        return no_content()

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
