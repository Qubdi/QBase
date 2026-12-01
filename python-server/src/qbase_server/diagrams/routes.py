"""Port of server/src/diagrams/routes.ts: diagrams (list, read, create, save, delete), their versions and the edit lock.

Who is calling is settled before the body is read (the app's prehandler runs first, and a route that takes a diagram sets
its own body limit): someone with no session is turned away and never makes the server buffer, inflate or parse a body that
can be tens of megabytes."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from qbase_server.audit.audit import audit, audit_diagram_save
from qbase_server.auth.hook import current_user, require_user, session_token
from qbase_server.auth.sessions import get_session_user
from qbase_server.config import Config
from qbase_server.db.client import Db
from qbase_server.diagrams.lock import HANDOFF_PREFIX, acquire_lock, release_lock
from qbase_server.diagrams.permissions import can_write, get_project_role, get_role
from qbase_server.diagrams.poke import answer_poke, poke_snapshot, send_poke, settle_pokes_on_release
from qbase_server.diagrams.service import (
    AUTO_PUBLISH_NOTE,
    latest_snapshot_listing,
    present_diagram,
    present_publish_status,
    present_saved,
    publish_snapshot,
)
from qbase_server.diagrams.summary import stat_values
from qbase_server.events import emit_link_changed, on_lock_event
from qbase_server.lib.body_limit import body_limit
from qbase_server.lib.depth import contains_nul, exceeds_depth
from qbase_server.lib.hash import diagram_fingerprint_async
from qbase_server.lib.limits import MAX_UNPAGED_ROWS
from qbase_server.lib.pg_date import pg_date
from qbase_server.lib.pg_errors import is_foreign_key_violation
from qbase_server.lib.rate_key import shared_user_limit
from qbase_server.lib.request_body import check, read_json
from qbase_server.lib.respond import ApiJSONResponse, fail, no_content, reply
from qbase_server.lib.safe_error import safe_error
from qbase_server.lib.sse_write import EVENT_STREAM_HEADERS, MAX_SSE_BUFFER_BYTES
from qbase_server.lib.validate import invalid, uuid_param
from qbase_server.share.tokens import hash_token  # noqa: F401

# A list not narrowed to one project is cut to this many diagrams unless the caller asks for another page size: it would
# read, sort and send every diagram there is. One project's list is bounded by the project.
DEFAULT_LIST_LIMIT = 100
# Deepest page the diagram list will skip to; narrow the list with `projectId` to go further.
MAX_LIST_OFFSET = 10_000
# Most versions the version list returns for one diagram, newest first.
MAX_LISTED_VERSIONS = 500
# The deepest nesting a saved diagram may have.
MAX_CONTENT_DEPTH = 100
# Versions one user may publish in a minute (the editor publishes on a click).
PUBLISH_RATE_LIMIT = 20

_NUMBER = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def _no_nulls(data: Any, keys: tuple[str, ...]) -> Any:
    """An optional field that is present must have a value: zod's `.optional()` takes a missing key, not a null."""
    if isinstance(data, dict):
        for key in keys:
            if key in data and data[key] is None:
                raise ValueError(f"Invalid input: {key} must not be null")
    return data


class DiagramContent(BaseModel):
    """A diagram's content is the editor's own JSON, so unknown keys pass through. What the server relies on is checked:
    the known collections are arrays and the known scalars are strings."""

    model_config = ConfigDict(extra="allow", strict=True)
    id: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=500)
    databaseType: str | None = Field(default=None, max_length=50)
    databaseEdition: str | None = Field(default=None, max_length=50)
    tables: list[Any] | None = None
    relationships: list[Any] | None = None
    dependencies: list[Any] | None = None
    areas: list[Any] | None = None
    customTypes: list[Any] | None = None
    notes: list[Any] | None = None

    @model_validator(mode="before")
    @classmethod
    def _checks(cls, data: Any) -> Any:
        _no_nulls(
            data,
            (
                "id",
                "name",
                "databaseType",
                "databaseEdition",
                "tables",
                "relationships",
                "dependencies",
                "areas",
                "customTypes",
                "notes",
            ),
        )
        # a real diagram nests a handful of levels; far deeper is an attempt to overflow the recursive hash
        if exceeds_depth(data, MAX_CONTENT_DEPTH):
            raise ValueError(f"content nests deeper than {MAX_CONTENT_DEPTH} levels")
        # the database cannot store U+0000 in jsonb: refuse it here, as a bad request
        if contains_nul(data):
            raise ValueError("content holds a NUL character")
        return data


def _title(value: Any) -> Any:
    """A title: trimmed, 1 to 200 characters, and no NUL (Postgres cannot store it)."""
    if not isinstance(value, str):
        return value
    text = value.strip(WHITESPACE_CHARS)
    if not 1 <= len(text) <= 200:
        raise ValueError("Title must be 1 to 200 characters")
    if "\u0000" in text:
        raise ValueError("title holds a NUL character")
    return text


from qbase_shared.js import WHITESPACE as WHITESPACE_CHARS  # noqa: E402


def _editor_id(value: Any) -> Any:
    """Names one open editor (a browser tab) for the diagram's edit lock. The `handoff:` names are the server's own."""
    if isinstance(value, str):
        if not 1 <= len(value) <= 100:
            raise ValueError("Editor id must be 1 to 100 characters")
        if value.startswith(HANDOFF_PREFIX):
            raise ValueError(f'an editor id cannot start with "{HANDOFF_PREFIX}"')
    return value


def _content(value: Any) -> Any:
    DiagramContent.model_validate(value)
    return value  # the editor's own JSON, kept as it came


def _project_id(value: Any) -> Any:
    if isinstance(value, str):
        uuid_param(value, "projectId")
    return value


class CreateBody(BaseModel):
    model_config = ConfigDict(strict=True)
    title: str
    content: dict[str, Any]
    # every diagram lives in a project
    projectId: str

    _t = field_validator("title", mode="before")(_title)
    _c = field_validator("content", mode="before")(_content)
    _p = field_validator("projectId", mode="before")(_project_id)


class UpdateBody(BaseModel):
    model_config = ConfigDict(strict=True)
    title: str | None = None
    content: dict[str, Any] | None = None
    autoPublish: bool | None = None
    # The `updatedAt` of the copy this edit is based on. Saving content needs it, so a save made on top of someone else's
    # newer one is refused instead of silently replacing it.
    baseUpdatedAt: Any = None
    # The editor making the change. Without one the change is taken to be the user's own API call.
    editorId: str | None = None

    _t = field_validator("title", mode="before")(_title)
    _c = field_validator("content", mode="before")(_content)
    _e = field_validator("editorId", mode="before")(_editor_id)

    @model_validator(mode="before")
    @classmethod
    def _present(cls, data: Any) -> Any:
        _no_nulls(data, ("title", "content", "autoPublish", "baseUpdatedAt", "editorId"))
        return data

    @field_validator("baseUpdatedAt", mode="after")
    @classmethod
    def _date(cls, value: Any) -> Any:
        return None if value is None else pg_date(value)

    @model_validator(mode="after")
    def _something(self) -> UpdateBody:
        if self.title is None and self.content is None and self.autoPublish is None:
            raise ValueError("nothing to update")
        if self.content is not None and self.baseUpdatedAt is None:
            raise ValueError("baseUpdatedAt is required when saving content")
        return self


class EditorBody(BaseModel):
    model_config = ConfigDict(strict=True)
    editorId: str
    _e = field_validator("editorId", mode="before")(_editor_id)


class AnswerBody(BaseModel):
    model_config = ConfigDict(strict=True)
    editorId: str
    accept: bool
    _e = field_validator("editorId", mode="before")(_editor_id)


class PublishBody(BaseModel):
    model_config = ConfigDict(strict=True)
    note: str | None = None

    @field_validator("note", mode="before")
    @classmethod
    def _note(cls, value: Any) -> Any:
        if isinstance(value, str):
            text = value.strip(WHITESPACE_CHARS)
            if len(text) > 500:
                raise ValueError("note is too long")
            return text
        return value

    @model_validator(mode="before")
    @classmethod
    def _present(cls, data: Any) -> Any:
        return _no_nulls(data, ("note",))


def _coerce_int(value: str, name: str, low: int, high: int | None) -> int:
    """`z.coerce.number().int().min().max()` on a query-string value."""
    text = value.strip()
    number: float
    if text == "":
        number = 0
    elif _NUMBER.fullmatch(text):
        number = float(text)
    else:
        raise invalid(name, "Invalid input: expected number")
    if not float(number).is_integer() or number < low or (high is not None and number > high):
        raise invalid(name, "Number out of range")
    return int(number)


def _seconds_left(at: datetime) -> int:
    """Whole seconds until a time, never below zero."""
    return max(0, round((at - datetime.now(UTC)).total_seconds()))


def diagrams_router(config: Config) -> APIRouter:
    diagram_limit = Depends(body_limit(config.diagram_body_limit))
    router = APIRouter(dependencies=[Depends(require_user)])
    publish_limit = shared_user_limit(PUBLISH_RATE_LIMIT)
    # how many lock streams each user has open here: one tab holds one, so a person with many tabs has many, but not
    # without limit (a script could otherwise open thousands, each with its own heartbeat and queries)
    streams_of: dict[str, int] = {}
    # every open lock stream's close, so shutting the app down ends them
    open_streams: set[Any] = set()
    router.open_streams = open_streams  # type: ignore[attr-defined]

    async def list_for(
        db: Db,
        me: dict[str, Any],
        *,
        id: str | None = None,
        project_id: str | None = None,
        limit: int | None = None,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """What the list shows for the diagrams the caller may see, newest first; one diagram when `id` is given. The
        database orders and cuts the list, so a page never reads the rest."""
        select = (
            'd.id::text as id, d.title, d.updated_at as "updatedAt", d.owner_id::text as "ownerId", u.email as "ownerEmail", '
            'd.project_id::text as "projectId", d.stat_database_type as "databaseType", '
            'd.stat_database_edition as "databaseEdition", d.stat_table_count as "tableCount", '
            'd.stat_relationship_count as "relationshipCount", d.stat_created_at as "createdAt"'
        )
        only = "(CAST(:id AS uuid) is null or d.id = CAST(:id AS uuid)) and (CAST(:pid AS uuid) is null or d.project_id = CAST(:pid AS uuid))"
        params: dict[str, Any] = {
            "id": id,
            "pid": project_id,
            "limit": limit if limit is not None else MAX_UNPAGED_ROWS,
            "offset": offset,
            "me": me["id"],
        }
        if me["isAdmin"]:
            # admins see every project's diagrams; others only their projects'
            rows = await db.fetch(
                f"""select {select} from diagrams d left join users u on u.id = d.owner_id where {only}
                    order by d.updated_at desc, d.id limit :limit offset :offset""",
                params,
            )
            rows = [{**r, "role": "owner"} for r in rows]
        else:
            rows = await db.fetch(
                f"""select {select}, pm.role from project_members pm
                    join diagrams d on d.project_id = pm.project_id left join users u on u.id = d.owner_id
                    where pm.user_id = CAST(:me AS uuid) and {only}
                      -- a viewer sees published copies only: a diagram with nothing published is not listed for them
                      and (pm.role <> 'viewer' or exists (select 1 from snapshots s where s.diagram_id = d.id))
                    -- a viewer sees the published time, so the list is ordered by that, not by the working copy's edits
                    order by (case when pm.role = 'viewer' then coalesce(
                        (select s.published_at from snapshots s where s.diagram_id = d.id order by s.version desc limit 1),
                        d.updated_at) else d.updated_at end) desc, d.id
                    limit :limit offset :offset""",
                params,
            )
        # viewers must not learn about unpublished renames
        latest = await latest_snapshot_listing(db, [r["id"] for r in rows if not can_write(r["role"])])
        out: list[dict[str, Any]] = []
        for r in rows:
            if can_write(r["role"]):
                out.append(r)
                continue
            last = latest.get(r["id"])
            # the query lists only published diagrams for viewers; one whose snapshots went since is left out
            if last is None:
                continue
            out.append(
                {
                    **r,
                    "title": last["title"],
                    "updatedAt": last["publishedAt"],
                    # who owns the working copy is for people who can edit it
                    "ownerEmail": None,
                    # the numbers describe what the viewer can open: the published copy
                    "databaseType": last["databaseType"],
                    "databaseEdition": last["databaseEdition"],
                    "tableCount": last["tableCount"],
                    "relationshipCount": last["relationshipCount"],
                    "createdAt": last["createdAt"],
                }
            )
        return out

    @router.get("")
    async def list_diagrams(request: Request) -> ApiJSONResponse:
        q = dict(request.query_params)
        limit = _coerce_int(q["limit"], "limit", 1, 500) if "limit" in q else None
        # deep pages scan and discard every row before them, so the depth is bounded
        offset = _coerce_int(q["offset"], "offset", 0, MAX_LIST_OFFSET) if "offset" in q else 0
        project_id = uuid_param(q["projectId"], "projectId") if "projectId" in q else None
        # paging is optional for one project's list: without `limit` all of it comes back
        rows = await list_for(
            request.app.db,
            request.state.user,
            limit=limit if limit is not None else (None if project_id else DEFAULT_LIST_LIMIT),
            offset=offset,
            project_id=project_id,
        )
        return reply(200, rows)

    # One row of the list, without the content: how the editor learns its role in a diagram without reading every diagram
    # the user can see.
    @router.get("/{id}/summary")
    async def summary(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        rows = await list_for(db, request.state.user, id=id)
        if not rows:
            # a viewer of a diagram with nothing published learns only that
            role = await get_role(db, id, request.state.user["id"])
            raise fail(404, {"error": "not_published" if role else "not_found"})
        return reply(200, rows[0])

    @router.post("", dependencies=[diagram_limit])
    async def create(request: Request) -> ApiJSONResponse:
        db = request.app.db
        body = check(CreateBody, await read_json(request, gunzip_limit=None))
        user_id = request.state.user["id"]
        # creating needs write access in the project; strangers get 404
        project_role = await get_project_role(db, body.projectId, user_id)
        if not project_role:
            raise fail(404, {"error": "not_found"})
        if not can_write(project_role):
            raise fail(403, {"error": "forbidden"})
        # the project can be deleted between the check and the insert
        made = await diagram_fingerprint_async(body.title, body.content)
        try:
            row = await db.fetchrow(
                """insert into diagrams (owner_id, project_id, title, content, content_hash, stat_database_type,
                       stat_database_edition, stat_table_count, stat_relationship_count, stat_created_at, stat_content_bytes)
                   values (CAST(:o AS uuid), CAST(:p AS uuid), :t, CAST(:c AS jsonb), :h, :s1, :s2, :s3, :s4, :s5, :s6)
                   returning id::text as id, owner_id::text as "ownerId", project_id::text as "projectId", title,
                             updated_at as "updatedAt", auto_publish as "autoPublish", content_hash as "contentHash\"""",
                {
                    "o": user_id,
                    "p": body.projectId,
                    "t": body.title,
                    "c": json.dumps(body.content, ensure_ascii=False),
                    "h": made["hash"],
                    **dict(
                        zip(
                            ("s1", "s2", "s3", "s4", "s5", "s6"), _stats_tuple(body.content, made["bytes"]), strict=True
                        )
                    ),
                },
            )
        except Exception as err:
            if is_foreign_key_violation(err):
                raise fail(404, {"error": "not_found"}) from err
            raise
        assert row is not None
        diagram = {**row, "content": body.content}
        await audit(
            db,
            user_id=user_id,
            action="diagram.create",
            diagram_id=diagram["id"],
            meta={"projectId": diagram["projectId"], "name": diagram["title"]},
        )
        role = await get_role(db, diagram["id"], user_id) or "owner"
        return reply(201, await present_diagram(db, diagram, role))

    async def acquire_if_there(db: Db, diagram_id: str, user_id: str, editor_id: str) -> dict[str, Any] | None:
        """The lock row points at the diagram: one deleted since the role check makes the insert fail on its foreign key,
        which is a 404, not a 500."""
        try:
            return await acquire_lock(db, diagram_id, user_id, editor_id)
        except Exception as err:
            if is_foreign_key_violation(err):
                return None
            raise

    # the publish badge's own read: no content, so refreshing it after every save does not download the diagram
    @router.get("/{id}/publish-status")
    async def publish_status(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        d = await db.fetchrow(
            'select id::text as id, title, content_hash as "contentHash", auto_publish as "autoPublish" from diagrams where id = CAST(:i AS uuid)',
            {"i": id},
        )
        if d is None:
            raise fail(404, {"error": "not_found"})
        return reply(200, await present_publish_status(db, d))

    @router.get("/{id}")
    async def get_diagram(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        d = await db.fetchrow(
            """select id::text as id, owner_id::text as "ownerId", project_id::text as "projectId", title, content,
                      content_hash as "contentHash", updated_at as "updatedAt", auto_publish as "autoPublish"
               from diagrams where id = CAST(:i AS uuid)""",
            {"i": id},
        )
        # deleted since the role check above
        if d is None:
            raise fail(404, {"error": "not_found"})
        shown = await present_diagram(db, d, role)
        # nothing published: a viewer sees neither the working title nor its edit time
        if not can_write(role) and shown["publishedVersion"] is None:
            raise fail(404, {"error": "not_published"})
        return reply(200, shown)

    @router.put("/{id}", dependencies=[diagram_limit])
    async def update(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        # the editor gzips a big last save so it fits a request sent as the page closes
        raw = await read_json(request, gunzip_limit=config.diagram_body_limit)
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        body = check(UpdateBody, raw)
        # one editor at a time: saving needs the lock, and takes it when free
        lock = await acquire_if_there(db, id, user["id"], body.editorId or f"api:{user['id']}")
        if lock is None:
            raise fail(404, {"error": "not_found"})
        if not lock["held"]:
            raise fail(
                423,
                {"error": "locked", "message": f"{lock['holder']} is editing this diagram.", "holder": lock["holder"]},
            )
        # The hash of what is saved, worked out here once so no read has to. A rename alone leaves it empty: the content is
        # not in hand, and the next read fills it in.
        sets: list[str] = []
        params: dict[str, Any] = {"i": id}
        if body.title is not None:
            sets.append("title = :title")
            params["title"] = body.title
        if body.autoPublish is not None:
            sets.append("auto_publish = :auto")
            params["auto"] = body.autoPublish
        if body.content is not None:
            title = body.title
            if title is None:
                row = await db.fetchrow("select title from diagrams where id = CAST(:i AS uuid)", {"i": id})
                title = row["title"] if row else None
            # the stats and the size come from the same walk as the hash; with no title to hash (the row is gone) only
            # the stats are used
            made = await diagram_fingerprint_async(title or "", body.content)
            sets += ["content = CAST(:content AS jsonb)", "content_hash = :hash"]
            params["content"] = json.dumps(body.content, ensure_ascii=False)
            params["hash"] = None if title is None else made["hash"]
            for column, value in stat_values(body.content, made["bytes"]).items():
                sets.append(f"{column} = :{column}")
                params[column] = value
        elif body.title is not None:
            sets.append("content_hash = NULL")
        now = datetime.now(UTC).replace(microsecond=(datetime.now(UTC).microsecond // 1000) * 1000)
        sets.append("updated_at = :now")
        params["now"] = now
        # the compare and the write are one statement, so two saves based on the same copy cannot both win. Times are
        # compared to the millisecond: that is all JSON carries.
        guard = ""
        if body.content is not None and body.baseUpdatedAt is not None:
            guard = " and date_trunc('milliseconds', updated_at) = :base"
            params["base"] = body.baseUpdatedAt
        d = await db.fetchrow(
            f"""update diagrams set {", ".join(sets)} where id = CAST(:i AS uuid){guard}
                returning id::text as id, owner_id::text as "ownerId", project_id::text as "projectId", title,
                          updated_at as "updatedAt", auto_publish as "autoPublish", content_hash as "contentHash\"""",
            params,
        )
        if d is None:
            # the diagram exists (checked above), so the base was stale
            current = await db.fetchrow(
                'select updated_at as "updatedAt" from diagrams where id = CAST(:i AS uuid)', {"i": id}
            )
            # not stale, gone: deleted since the role check above
            if current is None:
                raise fail(404, {"error": "not_found"})
            raise fail(
                409,
                {
                    "error": "conflict",
                    "message": "Someone else saved this diagram after the copy you started from.",
                    "updatedAt": current["updatedAt"],
                },
            )
        await audit_diagram_save(db, user_id=user["id"], diagram_id=id, interval_minutes=config.audit_save_minutes)
        if d["autoPublish"]:
            snap = await publish_snapshot(
                db,
                id,
                user["id"],
                note=AUTO_PUBLISH_NOTE,
                auto=True,
                only_if_changed=True,
                keep=config.snapshot_keep,
                coalesce_seconds=config.auto_publish_coalesce_seconds,
            )
            # a rewrite of the last auto snapshot is the same version again
            if snap and not snap["coalesced"]:
                await audit(
                    db, user_id=user["id"], action="diagram.publish", diagram_id=id, meta={"version": snap["version"]}
                )
        return reply(200, await present_saved(db, d, role))

    # The editor asks for this when it opens the diagram and again every few seconds. `held: false` means someone else is
    # editing: open read-only.
    @router.post("/{id}/lock")
    async def lock_diagram(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        body = check(EditorBody, raw)
        lock = await acquire_if_there(db, id, user["id"], body.editorId)
        if lock is None:
            raise fail(404, {"error": "not_found"})
        return reply(200, {"held": True} if lock["held"] else {"held": False, "holder": lock["holder"]})

    @router.delete("/{id}/lock")
    async def unlock_diagram(id: str, request: Request) -> Any:
        db = request.app.db
        user = request.state.user
        uuid_param(id)
        body = check(EditorBody, dict(request.query_params))
        released = await release_lock(db, id, user["id"], body.editorId)
        # someone who asked this editor to step out can have the diagram now
        if released:
            try:
                await settle_pokes_on_release(db, id, user["id"], body.editorId)
            except Exception as err:
                request.state.log.error({"err": safe_error(err)}, "lock release: telling the waiting editor failed")
        return no_content()

    # An editor who finds the diagram locked asks its holder to step out. The answer comes back on the lock stream below;
    # the holder is told there too.
    @router.post("/{id}/lock/poke")
    async def poke(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        body = check(EditorBody, raw)
        res = await send_poke(db, id, {"id": user["id"], "email": user["email"]}, body.editorId)
        if res is None:
            raise fail(404, {"error": "not_found"})
        status = res["status"]
        if status == "granted":
            return reply(200, {"status": "granted"})
        if status == "sent":
            return reply(
                202,
                {
                    "status": "sent",
                    "pokeId": res["pokeId"],
                    "waitSeconds": _seconds_left(res["expiresAt"]),
                    "holder": res["holder"],
                },
            )
        if status == "cooldown":
            wait = res["retryAfterSeconds"]
            return reply(429, {"error": "poke_cooldown", "retryAfterSeconds": wait}, {"retry-after": str(wait)})
        if status == "pending":
            return reply(409, {"error": "poke_pending"})
        return reply(409, {"error": "lock_busy"})

    # The holder's answer to a poke: agreeing hands it the lock.
    @router.post("/{id}/lock/pokes/{poke_id}/answer")
    async def answer(id: str, poke_id: str, request: Request) -> Any:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        uuid_param(poke_id, "pokeId")
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        body = check(AnswerBody, raw)
        res = await answer_poke(db, id, poke_id, {"id": user["id"]}, body.editorId, body.accept)
        status = res["status"]
        if status == "ok":
            return no_content()
        codes = {
            "not_found": (404, "not_found"),
            "expired": (410, "poke_expired"),
            "answered": (409, "poke_answered"),
            "lock_changed": (409, "lock_changed"),
        }
        code, error = codes[status]
        return reply(code, {"error": error})

    # What an open editor hears about the lock the moment it happens: for the holder, a request to step out; for the one
    # who asked, the answer.
    @router.get("/{id}/lock/events")
    async def lock_events(id: str, request: Request) -> Any:
        app = request.app
        db: Db = app.db
        user = request.state.user
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        editor_id = check(EditorBody, dict(request.query_params)).editorId
        if streams_of.get(user["id"], 0) >= app.config.sse_max_lock_per_user:
            raise fail(429, {"error": "too_many_streams"})
        # no await between the check above and this count, so two requests cannot both pass at the limit
        streams_of[user["id"]] = streams_of.get(user["id"], 0) + 1
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        told: set[str] = set()
        state = SimpleNamespace(closed=False, pending=0)
        cleanup: list[Any] = []

        def close() -> None:
            if state.closed:
                return
            state.closed = True
            open_streams.discard(close)
            left = streams_of.get(user["id"], 1) - 1
            if left > 0:
                streams_of[user["id"]] = left
            else:
                streams_of.pop(user["id"], None)
            for fn in cleanup:
                fn()
            queue.put_nowait(None)

        open_streams.add(close)

        def send(chunk: str) -> None:
            # a viewer that cannot keep up is cut off instead of buffering for ever
            queue.put_nowait(chunk)
            state.pending += len(chunk.encode())
            if state.pending > MAX_SSE_BUFFER_BYTES:
                close()

        def tell(ev: dict[str, Any]) -> None:
            key = f"{ev['kind']}:{ev['pokeId']}:{ev.get('outcome', '')}"
            if key in told:
                return
            told.add(key)
            # what the editor needs, not who it was addressed to
            if ev["kind"] == "poke":
                data = {
                    "pokeId": ev["pokeId"],
                    "from": ev["from"],
                    # how long is left, so a browser whose clock is off still counts it right
                    "waitSeconds": _seconds_left(pg_date(ev["expiresAt"])),
                }
            else:
                data = {"pokeId": ev["pokeId"], "outcome": ev["outcome"]}
            send(f"event: {ev['kind']}\ndata: {json.dumps(data, ensure_ascii=False, separators=(',', ':'))}\n\n")

        # listen first, then read what was missed, so nothing falls between
        def on_event(ev: dict[str, Any]) -> None:
            if state.closed or ev["diagramId"] != id or ev["toUser"] != user["id"] or ev["toEditor"] != editor_id:
                return
            tell(ev)

        cleanup.append(on_lock_event(on_event))

        async def catch_up() -> None:
            try:
                for ev in await poke_snapshot(db, id, user["id"], editor_id):
                    if not state.closed:
                        tell(ev)
            except Exception as err:
                request.state.log.error({"err": safe_error(err)}, "lock events: reading what was missed failed")

        async def heartbeat() -> None:
            # The stream is only for the signed-in editor who opened it: each ping first checks the session and the right to
            # edit are still there.
            while not state.closed:
                await asyncio.sleep(app.config.sse_heartbeat_seconds)
                if state.closed:
                    return
                try:
                    still = await get_session_user(db, session_token(request), app.config.session_idle_days * 86_400)
                    if not still or still["id"] != user["id"]:
                        return close()
                    now_role = await get_role(db, id, user["id"])
                    if not now_role or not can_write(now_role):
                        return close()
                except Exception as err:
                    request.state.log.error({"err": safe_error(err)}, "lock events: heartbeat check failed")
                    return close()
                send(": ping\n\n")
                # Events are not replayed, and the database's LISTEN connection can drop and reconnect: an event sent in
                # that gap would never arrive. Reading what was missed again each beat bounds the loss to one heartbeat.
                await catch_up()

        tasks = [asyncio.ensure_future(catch_up()), asyncio.ensure_future(heartbeat())]
        cleanup.append(lambda: [t.cancel() for t in tasks])

        async def stream() -> AsyncIterator[str]:
            try:
                yield ": connected\n\n"
                while True:
                    chunk = await queue.get()
                    if chunk is None:
                        return
                    state.pending -= len(chunk.encode())
                    yield chunk
            finally:
                close()

        return StreamingResponse(stream(), headers={"content-type": "text/event-stream", **EVENT_STREAM_HEADERS})

    @router.delete("/{id}")
    async def delete(id: str, request: Request) -> Response:
        db = request.app.db
        user = request.state.user
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if role != "owner":
            raise fail(403, {"error": "forbidden"})
        # the diagram is about to go, so note what it was for the log
        gone = await db.fetchrow(
            'select title, project_id::text as "projectId" from diagrams where id = CAST(:i AS uuid)', {"i": id}
        )
        # its links die with it: tell their open live streams to look again
        links = await db.fetch("select id::text as id from share_links where diagram_id = CAST(:i AS uuid)", {"i": id})
        # the delete and its log row together: no diagram is gone unrecorded
        async with db.transaction() as tx:
            await tx.execute("delete from diagrams where id = CAST(:i AS uuid)", {"i": id})
            await audit(
                tx,
                user_id=user["id"],
                action="diagram.delete",
                diagram_id=id,
                meta={"projectId": gone["projectId"] if gone else None, "name": gone["title"] if gone else None},
            )
        for link in links:
            emit_link_changed(link["id"])
        return no_content()

    # each publish stores a snapshot of up to the body limit: a script that loops over it would fill the table, so a user
    # gets a few a minute
    @router.post("/{id}/publish")
    async def publish(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        hook_request = SimpleNamespace(
            user=user,
            cookies=request.cookies,
            ip=request.state.client_ip,
            protocol=request.state.protocol,
            server=request.app,
        )
        hook_reply = _LimitReply()
        await publish_limit(hook_request, hook_reply)
        if hook_reply.sent:
            raise fail(hook_reply.status, hook_reply.body, hook_reply.headers)
        uuid_param(id)
        role = await get_role(db, id, user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})
        body = check(PublishBody, raw if raw is not None else {})
        snap = await publish_snapshot(db, id, user["id"], note=body.note, keep=config.snapshot_keep)
        if snap is None:
            raise fail(404, {"error": "not_found"})
        await audit(db, user_id=user["id"], action="diagram.publish", diagram_id=id, meta={"version": snap["version"]})
        return reply(201, {"version": snap["version"], "note": snap["note"], "publishedAt": snap["publishedAt"]})

    @router.get("/{id}/versions")
    async def versions(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        rows = await db.fetch(
            """select s.version, s.note, s.published_at as "publishedAt", u.email as "publishedBy"
               from snapshots s left join users u on u.id = s.published_by
               where s.diagram_id = CAST(:i AS uuid) order by s.version desc limit :n""",
            # SNAPSHOT_KEEP=0 keeps every version, so the list is bounded here
            {"i": id, "n": MAX_LISTED_VERSIONS},
        )
        # who published is for people who can edit; a viewer sees the versions
        return reply(200, rows if can_write(role) else [{**r, "publishedBy": None} for r in rows])

    @router.get("/{id}/versions/{version}")
    async def version(id: str, version: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        number = _coerce_int(version, "version", 1, 2147483647)
        role = await get_role(db, id, request.state.user["id"])
        if not role:
            raise fail(404, {"error": "not_found"})
        snap = await db.fetchrow(
            """select version, title, content, note, published_at as "publishedAt" from snapshots
               where diagram_id = CAST(:i AS uuid) and version = :v""",
            {"i": id, "v": number},
        )
        if snap is None:
            raise fail(404, {"error": "not_found"})
        return reply(200, snap)

    return router


class _LimitReply:
    """What a `shared_user_limit` hook is told; kept to answer from."""

    def __init__(self) -> None:
        self.status = 200
        self.headers: dict[str, str] = {}
        self.body: Any = None
        self.sent = False

    def code(self, status: int) -> _LimitReply:
        self.status = status
        return self

    def header(self, name: str, value: Any) -> _LimitReply:
        self.headers[name] = str(value)
        return self

    def send(self, body: Any) -> _LimitReply:
        self.body, self.sent = body, True
        return self


def _stats_tuple(content: Any, content_bytes: int) -> tuple[Any, ...]:
    values = stat_values(content, content_bytes)
    return (
        values["stat_database_type"],
        values["stat_database_edition"],
        values["stat_table_count"],
        values["stat_relationship_count"],
        values["stat_created_at"],
        values["stat_content_bytes"],
    )


__all__ = ["RequestValidationError", "current_user", "diagrams_router", "invalid"]
