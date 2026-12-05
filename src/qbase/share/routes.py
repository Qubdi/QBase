"""Port of node-reference:server/src/share/routes.ts: share links. The editor-facing management of a diagram's links (create, list, change,
revoke, regenerate), and the public, token-based, read-only side (the page's data and its live event stream). The public side
never exposes the working copy."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, field_validator, model_validator

from qbase.audit.audit import audit
from qbase.auth.hook import address_limit, require_user, session_token
from qbase.auth.sessions import get_session_user
from qbase.config import Config
from qbase.db.client import Db
from qbase.diagrams.permissions import can_write, get_role
from qbase.events import emit_link_changed as emit_link_changed
from qbase.events import on_link_changed, on_publish, spawn
from qbase.introspect.crypto_box import CryptoBox
from qbase.lib.pg_errors import is_foreign_key_violation
from qbase.lib.rate_key import address_key
from qbase.lib.request_body import check, read_json
from qbase.lib.respond import ApiJSONResponse, fail, iso, no_content, reply
from qbase.lib.safe_error import safe_error
from qbase.lib.sse_write import EVENT_STREAM_HEADERS, MAX_SSE_BUFFER_BYTES
from qbase.lib.validate import uuid_param
from qbase.share.access import resolve_link_by_id, resolve_token
from qbase.share.active import active_link_sql, counted_link_sql
from qbase.share.tokens import generate_token, hash_token
from qbase.share.viewers import ViewerCaps, acquire_viewer, release_viewer, renew_viewer

# most links the editor's list returns for one diagram, newest first
MAX_LISTED_LINKS = 200
# most links one diagram may have open at once; revoke one to make another
MAX_ACTIVE_LINKS = 100


def link_create_lock_key(diagram_id: str) -> str:
    """The lock creating a link takes, so creates for one diagram go one at a time."""
    return f"share-links:{diagram_id}"


_DATETIME = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z")
_LINK_COLUMNS = (
    'id::text as id, diagram_id::text as "diagramId", token_enc as "tokenEnc", access, expires_at as "expiresAt", live, '
    'created_at as "createdAt", revoked_at as "revokedAt"'
)


def _future_date(value: Any) -> Any:
    """`z.string().datetime()` that is in the future."""
    if value is None:
        return None
    if not isinstance(value, str) or not _DATETIME.fullmatch(value):
        raise ValueError("Invalid ISO datetime")
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as err:
        raise ValueError("Invalid ISO datetime") from err
    if at <= datetime.now(UTC):
        raise ValueError("expiresAt must be in the future")
    return at


def _access(value: Any) -> Any:
    if isinstance(value, str) and value not in ("anyone", "signed_in", "off"):
        raise ValueError("Invalid option: expected one of anyone|signed_in|off")
    return value


class CreateBody(BaseModel):
    model_config = ConfigDict(strict=True)
    access: str = "anyone"
    expiresAt: Any = None
    live: bool = False

    _a = field_validator("access", mode="before")(_access)
    _e = field_validator("expiresAt", mode="before")(_future_date)


class PatchBody(BaseModel):
    model_config = ConfigDict(strict=True)
    access: str | None = None
    expiresAt: Any = None
    live: bool | None = None

    _a = field_validator("access", mode="before")(_access)
    _e = field_validator("expiresAt", mode="before")(_future_date)

    @model_validator(mode="before")
    @classmethod
    def _no_nulls(cls, data: Any) -> Any:
        if isinstance(data, dict):
            for key in ("access", "live"):
                if key in data and data[key] is None:
                    raise ValueError(f"{key} must not be null")
        return data

    @model_validator(mode="after")
    def _something(self) -> PatchBody:
        if not self.model_fields_set:
            raise ValueError("nothing to update")
        return self


def _present(link: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": link["id"],
        "diagramId": link["diagramId"],
        "access": link["access"],
        "expiresAt": link["expiresAt"],
        "live": link["live"],
        "createdAt": link["createdAt"],
        "revokedAt": link["revokedAt"],
    }


def share_management_router(config: Config) -> APIRouter:
    """Editor-facing management of a diagram's share links (mounted under /diagrams)."""
    router = APIRouter(dependencies=[Depends(require_user)])
    # Active links stay copyable: the token is kept encrypted while the link lives and wiped when it is revoked. Without a
    # key, tokens are shown once.
    box = CryptoBox(config.connection_key, "share-link") if config.connection_key else None

    def sealed(link_id: str, token: str) -> str | None:
        # the link's id is bound to its token, so a token copied to another link does not open
        return box.encrypt(token, link_id) if box else None

    def unsealed(link: dict[str, Any]) -> str | None:
        if not box or not link["tokenEnc"] or link["revokedAt"]:
            return None
        try:
            return box.decrypt(link["tokenEnc"], link["id"])
        except Exception:
            # a changed key: the link works, only its URL cannot be shown
            return None

    async def require_writer(db: Db, diagram_id: str, user_id: str) -> None:
        """Resolves the role and enforces owner/editor, or answers 404/403."""
        role = await get_role(db, diagram_id, user_id)
        if not role:
            raise fail(404, {"error": "not_found"})
        if not can_write(role):
            raise fail(403, {"error": "forbidden"})

    async def find_link(db: Db, diagram_id: str, link_id: str) -> dict[str, Any] | None:
        return await db.fetchrow(
            f"select {_LINK_COLUMNS} from share_links where id = CAST(:l AS uuid) and diagram_id = CAST(:d AS uuid)",
            {"l": link_id, "d": diagram_id},
        )

    @router.get("/{id}/share-links")
    async def list_links(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        uuid_param(id)
        await require_writer(db, id, request.state.user["id"])
        rows = await db.fetch(
            f"""select {_LINK_COLUMNS} from share_links l where l.diagram_id = CAST(:d AS uuid)
                -- links that can be opened come first, then the ones nobody revoked, so revoked ones never push a working
                -- link off the list
                order by coalesce({active_link_sql("l")}, false) desc, (l.revoked_at is null) desc, l.created_at desc
                limit :n""",
            {"d": id, "n": MAX_LISTED_LINKS},
        )
        # no token field at all when it cannot be shown (Node's undefined is dropped from the JSON, not sent as null)
        return reply(200, [{**_present(r), **({"token": t} if (t := unsealed(r)) is not None else {})} for r in rows])

    @router.post("/{id}/share-links")
    async def create_link(id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        await require_writer(db, id, user["id"])
        body = check(CreateBody, raw if raw is not None else {})
        token = generate_token()
        link_id = str(uuid.uuid4())
        # the count and the insert are one step per diagram: creates that arrive together queue on this lock, so none passes
        # the cap on a count another is about to change. The lock is not on the diagram row, so saves are never held up.
        try:
            async with db.transaction() as tx:
                await tx.execute(
                    "select pg_advisory_xact_lock(hashtextextended(:k, 0))", {"k": link_create_lock_key(id)}
                )
                open_count = await tx.fetchval(
                    f"select count(*)::int from share_links l where l.diagram_id = CAST(:d AS uuid) and {counted_link_sql('l')}",
                    {"d": id},
                )
                created = None
                if open_count < MAX_ACTIVE_LINKS:
                    # the id is chosen here, not by the database, to be sealed with the token
                    created = await tx.fetchrow(
                        f"""insert into share_links (id, diagram_id, token_hash, token_enc, access, expires_at, live, created_by)
                            values (CAST(:i AS uuid), CAST(:d AS uuid), :h, :enc, CAST(:a AS share_access), :exp, :live, CAST(:u AS uuid))
                            returning {_LINK_COLUMNS}""",
                        {
                            "i": link_id,
                            "d": id,
                            "h": hash_token(token),
                            "enc": sealed(link_id, token),
                            "a": body.access,
                            "exp": body.expiresAt,
                            "live": body.live,
                            "u": user["id"],
                        },
                    )
        except Exception as err:
            # the diagram was deleted since the writer check: its foreign key refuses the link
            if is_foreign_key_violation(err):
                raise fail(404, {"error": "not_found"}) from err
            raise
        if created is None:
            raise fail(409, {"error": "too_many_links"})
        await audit(
            db,
            user_id=user["id"],
            action="share.create",
            diagram_id=id,
            meta={"linkId": created["id"], "access": created["access"]},
        )
        return reply(201, {**_present(created), "token": token})

    @router.patch("/{id}/share-links/{link_id}")
    async def update_link(id: str, link_id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        uuid_param(id)
        uuid_param(link_id, "linkId")
        await require_writer(db, id, user["id"])
        link = await find_link(db, id, link_id)
        if link is None:
            raise fail(404, {"error": "not_found"})
        # a revoked link is gone for good: changing it would tell viewers and the log about an edit that did nothing
        if link["revokedAt"]:
            raise fail(409, {"error": "revoked"})
        body = check(PatchBody, raw)
        expires_given = "expiresAt" in body.model_fields_set
        next_expires = body.expiresAt if expires_given else link["expiresAt"]
        # A link that takes a place (not revoked, not expired) must fit under the cap. Check it under the same lock creates
        # take, so a PATCH cannot slip past a create (or another PATCH) in flight.
        takes_place = not next_expires or next_expires > datetime.now(UTC)
        sets: list[str] = []
        params: dict[str, Any] = {"l": link_id, "d": id}
        if body.access is not None:
            sets.append("access = CAST(:a AS share_access)")
            params["a"] = body.access
        if body.live is not None:
            sets.append("live = :live")
            params["live"] = body.live
        if expires_given:
            sets.append("expires_at = :exp")
            params["exp"] = body.expiresAt
        async with db.transaction() as tx:
            if takes_place:
                await tx.execute(
                    "select pg_advisory_xact_lock(hashtextextended(:k, 0))", {"k": link_create_lock_key(id)}
                )
                others = await tx.fetchval(
                    f"""select count(*)::int from share_links l where l.diagram_id = CAST(:d AS uuid)
                        and l.id <> CAST(:l AS uuid) and {counted_link_sql("l")}""",
                    {"d": id, "l": link_id},
                )
                if others >= MAX_ACTIVE_LINKS:
                    raise fail(409, {"error": "too_many_links"})
            updated = await tx.fetchrow(
                f"update share_links set {', '.join(sets)} where id = CAST(:l AS uuid) and revoked_at is null returning {_LINK_COLUMNS}",
                params,
            )
        # the link went away meanwhile
        if updated is None:
            raise fail(404, {"error": "not_found"})
        # tell the viewers first: the change is done, and a log row that fails must not leave them on the old access
        emit_link_changed(link_id)
        await audit(
            db,
            user_id=user["id"],
            action="share.update",
            diagram_id=id,
            meta={
                "linkId": link_id,
                "access": updated["access"],
                # the fields this request changed, in their new state
                **({"expiresAt": iso(updated["expiresAt"]) if updated["expiresAt"] else None} if expires_given else {}),
                **({"live": updated["live"]} if body.live is not None else {}),
            },
        )
        return reply(200, _present(updated))

    @router.delete("/{id}/share-links/{link_id}")
    async def revoke_link(id: str, link_id: str, request: Request) -> Response:
        db = request.app.db
        user = request.state.user
        uuid_param(id)
        uuid_param(link_id, "linkId")
        await require_writer(db, id, user["id"])
        link = await find_link(db, id, link_id)
        if link is None:
            raise fail(404, {"error": "not_found"})
        if not link["revokedAt"]:
            # the UPDATE itself says who revoked it: of two racing requests only one changes the row, so only one writes the
            # audit entry
            revoked = await db.fetch(
                "update share_links set revoked_at = now(), token_enc = null where id = CAST(:l AS uuid) and revoked_at is null returning id",
                {"l": link_id},
            )
            # cut the viewers off first: a log row that fails must not leave them connected
            emit_link_changed(link_id)
            if revoked:
                await audit(
                    db,
                    user_id=user["id"],
                    action="share.revoke",
                    diagram_id=id,
                    meta={"linkId": link_id, "access": link["access"], "madeAt": iso(link["createdAt"])},
                )
        else:
            emit_link_changed(link_id)
        return no_content()

    @router.post("/{id}/share-links/{link_id}/regenerate")
    async def regenerate_link(id: str, link_id: str, request: Request) -> ApiJSONResponse:
        db = request.app.db
        user = request.state.user
        raw = await read_json(request)
        del raw
        uuid_param(id)
        uuid_param(link_id, "linkId")
        await require_writer(db, id, user["id"])
        link = await find_link(db, id, link_id)
        if link is None:
            raise fail(404, {"error": "not_found"})
        if link["revokedAt"]:
            raise fail(409, {"error": "revoked"})
        token = generate_token()
        updated = await db.fetchrow(
            # a revoke that landed after the check above must not be undone
            f"""update share_links set token_hash = :h, token_enc = :enc where id = CAST(:l AS uuid) and revoked_at is null
                returning {_LINK_COLUMNS}""",
            {"h": hash_token(token), "enc": sealed(link_id, token), "l": link_id},
        )
        if updated is None:
            raise fail(409, {"error": "revoked"})
        # viewers on the old URL are cut off; the old token no longer resolves (before the log row, so a failing one cannot
        # leave them connected)
        emit_link_changed(link_id)
        await audit(db, user_id=user["id"], action="share.regenerate", diagram_id=id, meta={"linkId": link_id})
        return reply(200, {**_present(updated), "token": token})

    return router


# a publish wakes every viewer of a link; they share one re-check of the link instead of running a query each
RECHECK_TTL_SECONDS = 2.0


def public_share_router(config: Config) -> APIRouter:
    """Public, token-based, read-only access. Never exposes the working copy."""
    # what a link shows is for whoever holds it now: the app's response shell sets no-store on every API answer (the event
    # stream sets its own cache-control)
    router = APIRouter(dependencies=[Depends(address_limit(config.share_rate_limit))])
    # Open live viewers are counted in the database (see viewers.py), per link so one link cannot hold unlimited sockets, and
    # per client address over all links so one address cannot take every slot. A row counts for three heartbeats after the
    # stream last renewed it.
    caps = ViewerCaps(config.sse_max_per_link, config.sse_max_per_ip, config.sse_heartbeat_seconds * 3 * 1000)
    rechecks: dict[str, tuple[float, asyncio.Future[dict[str, Any]]]] = {}

    def still_valid_shared(
        db: Db, link_id: str, opened_with: str, user: dict[str, Any] | None, fresh: bool = False
    ) -> asyncio.Future[dict[str, Any]]:
        key = f"{link_id}:{opened_with}:{(user or {}).get('id', '')}"
        now = asyncio.get_event_loop().time()
        hit = rechecks.get(key)
        if not fresh and hit is not None and now - hit[0] < RECHECK_TTL_SECONDS:
            return hit[1]

        async def check_now() -> dict[str, Any]:
            c = await resolve_link_by_id(db, link_id, user)
            ok = c["ok"]
            return {
                "valid": bool(ok and c["link"].live and c["link"].token_hash == opened_with),
                "access": c["link"].access if ok else None,
            }

        result = asyncio.ensure_future(check_now())
        rechecks[key] = (now, result)

        def failed(done: asyncio.Future[dict[str, Any]]) -> None:
            if done.cancelled() or done.exception() is not None:
                rechecks.pop(key, None)

        result.add_done_callback(failed)
        # forget old entries so the map stays small
        for k in [k for k, v in rechecks.items() if now - v[0] > RECHECK_TTL_SECONDS]:
            del rechecks[k]
        return result

    def refuse(check: dict[str, Any]) -> Any:
        if check["reason"] == "login_required":
            return fail(401, {"error": "login_required"})
        return fail(404, {"error": "not_found"})

    # The answer for a snapshot is the same bytes for every viewer of the link (only `live` differs), and the snapshot cache hands
    # out one object for a diagram until it reloads or a publish drops it. So the answer is encoded once per snapshot object,
    # not once per request: the diagram can be hundreds of kilobytes. An entry is good only while the cache still returns the
    # very object it was made from (`is`), so a new version can never be served as the old one.
    encoded: dict[str, tuple[dict[str, Any], dict[bool, bytes]]] = {}
    MAX_ENCODED = 16

    def encoded_answer(diagram_id: str, snap: dict[str, Any], live: bool) -> bytes:
        entry = encoded.get(diagram_id)
        if entry is None or entry[0] is not snap:
            entry = (snap, {})
            encoded[diagram_id] = entry
            while len(encoded) > MAX_ENCODED:
                del encoded[next(iter(encoded))]
        body = entry[1].get(live)
        if body is None:
            body = ApiJSONResponse(None).render(
                {
                    "title": snap["title"],
                    "content": snap["content"],
                    "version": snap["version"],
                    "publishedAt": snap["published_at"],
                    "live": live,
                }
            )
            entry[1][live] = body
        return body

    @router.get("/{token}")
    async def shared_diagram(token: str, request: Request) -> Response:
        app = request.app
        check_result = await resolve_token(app.db, token, request.state.user)
        if not check_result["ok"]:
            raise refuse(check_result)
        snap = await app.snapshots.get(check_result["link"].diagram_id)
        # the link is fine; nothing has been published to show yet
        if not snap:
            raise fail(404, {"error": "not_published"})
        return Response(
            encoded_answer(check_result["link"].diagram_id, snap, check_result["link"].live),
            status_code=200,
            media_type="application/json",
        )

    @router.get("/{token}/events")
    async def shared_events(token: str, request: Request) -> Any:
        app = request.app
        db: Db = app.db
        user = request.state.user
        check_result = await resolve_token(db, token, user)
        if not check_result["ok"]:
            raise refuse(check_result)
        link = check_result["link"]
        if not link.live:
            raise fail(404, {"error": "not_found"})
        link_id, diagram_id, opened_with = link.id, link.diagram_id, link.token_hash
        ip = address_key(request.state.client_ip)
        viewer_id = await acquire_viewer(db, link_id, ip, caps)
        if not viewer_id:
            raise fail(429, {"error": "too_many_viewers"})

        queue: asyncio.Queue[str | None] = asyncio.Queue()
        state = SimpleNamespace(closed=False, pending=0)
        cleanup: list[Any] = []

        def close() -> None:
            if state.closed:
                return
            state.closed = True
            app.open_streams.discard(close)
            # a failure here only leaves a row that expires by itself
            spawn(_release(db, viewer_id, request))
            for fn in cleanup:
                fn()
            queue.put_nowait(None)

        app.open_streams.add(close)

        def send(chunk: str) -> None:
            # a viewer that cannot keep up is cut off instead of buffering events in memory for ever
            queue.put_nowait(chunk)
            state.pending += len(chunk.encode())
            if state.pending > MAX_SSE_BUFFER_BYTES:
                close()

        async def still_valid(fresh: bool = False) -> bool:
            return bool((await asyncio.shield(still_valid_shared(db, link_id, opened_with, user, fresh)))["valid"])

        # The listeners run detached from any request, so a database error in one must not end the process: the viewer's
        # stream closes instead; the browser reconnects.
        async def on_published(changed: str, version: int) -> None:
            if state.closed or changed != diagram_id:
                return
            try:
                if not await still_valid():
                    return close()
                send(f"event: version\ndata: {json.dumps({'version': version}, separators=(',', ':'))}\n\n")
            except Exception as err:
                request.state.log.error({"err": safe_error(err)}, "share events: publish check failed")
                close()

        async def on_changed(changed: str) -> None:
            if state.closed or changed != link_id:
                return
            try:
                if not await still_valid(True):
                    close()
            except Exception as err:
                request.state.log.error({"err": safe_error(err)}, "share events: link check failed")
                close()

        cleanup.append(on_publish(lambda changed, version: spawn(on_published(changed, version))))
        cleanup.append(on_link_changed(lambda changed: spawn(on_changed(changed))))

        # A link that needs a sign-in also needs the viewer to stay signed in: each ping first checks the session is still
        # alive. The check is skipped for links open to anyone.
        async def heartbeat() -> None:
            while not state.closed:
                await asyncio.sleep(config.sse_heartbeat_seconds)
                if state.closed:
                    return
                try:
                    # the link's access may have changed since this stream opened: read it again
                    now = await asyncio.shield(still_valid_shared(db, link_id, opened_with, user))
                    if not now["valid"]:
                        return close()
                    await renew_viewer(db, viewer_id, link_id, ip, caps.ttl_ms)
                    if now["access"] == "signed_in" and user:
                        still = await get_session_user(db, session_token(request), config.session_idle_days * 86_400)
                        if not still or still["id"] != user["id"]:
                            return close()
                except Exception as err:
                    request.state.log.error({"err": safe_error(err)}, "share events: heartbeat check failed")
                    return close()
                # The ping names the newest version: a publish that fell in a gap of the listening connection is never
                # replayed, so a viewer that finds the number ahead of its own reloads.
                version: int | None = None
                try:
                    version = await app.snapshots.version(diagram_id)
                except Exception as err:
                    request.state.log.error({"err": safe_error(err)}, "share events: version read failed")
                if state.closed:
                    return
                if version is None:
                    send(": ping\n\n")
                else:
                    send(f"event: ping\ndata: {json.dumps({'version': version}, separators=(',', ':'))}\n\n")

        task = asyncio.ensure_future(heartbeat())
        cleanup.append(task.cancel)
        if link.expires_at:
            seconds = (link.expires_at - datetime.now(UTC)).total_seconds()
            if 0 < seconds < 2**31 / 1000:
                timer = asyncio.get_event_loop().call_later(seconds, close)
                cleanup.append(timer.cancel)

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

    return router


async def _release(db: Db, viewer_id: str, request: Request) -> None:
    try:
        await release_viewer(db, viewer_id)
    except Exception as err:
        request.state.log.error({"err": safe_error(err)}, "share events: viewer release failed")
