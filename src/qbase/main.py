"""The application (port of node-reference:server/src/app.ts): `create_app(config, db)` builds the FastAPI app.

One ASGI middleware (`ApiShell`) stands where Fastify's hooks stood: the request id and the log lines, CORS, the Origin
check on changing requests, the security headers on every response, and the error answers (nothing a server error
says goes to the client). The routes mount under /api when the server also serves the editor (WEB_DIR), at the root
otherwise."""

from __future__ import annotations

import asyncio
import json
import re
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any, TextIO
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from qbase.admin.routes import admin_router
from qbase.auth.guards import create_auth_guards
from qbase.auth.hook import api_prehandler
from qbase.auth.qauth import QauthClient, create_qauth_client
from qbase.auth.routes import auth_router
from qbase.auth.step_up import create_step_up
from qbase.config import Config
from qbase.db.client import Db, create_db
from qbase.diagrams.routes import diagrams_router
from qbase.drift.routes import drift_router
from qbase.introspect.routes import create_introspector_factory, introspect_router
from qbase.lib.body_limit import limited
from qbase.lib.client_ip import client_ip, header, request_protocol
from qbase.lib.counters import Counters, create_counters
from qbase.lib.log import Logger
from qbase.lib.rate_key import RequestHook, shared_user_limit
from qbase.lib.request_context import client_ip as client_ip_var
from qbase.lib.request_context import request_id as request_id_var
from qbase.lib.respond import Respond
from qbase.lib.safe_error import safe_error
from qbase.lib.security_headers import API_SECURITY_HEADERS, hsts_headers
from qbase.lint.routes import lint_router
from qbase.members.routes import members_router
from qbase.projects.routes import projects_router
from qbase.share.routes import public_share_router, share_management_router
from qbase.share.snapshot_cache import SnapshotCache, create_snapshot_cache
from qbase.web import API_PREFIX, WEB_SECURITY_HEADERS, is_api_path, not_found, web_router

Scope = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]
Send = Callable[[MutableMapping[str, Any]], Awaitable[None]]

# calls a minute one signed-in user may make in all (far above what the editor does; a script that sends the heavy
# routes without end is what it stops)
USER_RATE_LIMIT = 600

# how long /health waits for the database before it says no
HEALTH_DB_TIMEOUT_SECONDS = 2.0

MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

# receiving one whole request, up to a 50 MB body, must finish within this
REQUEST_TIMEOUT_MS = 120_000
# an idle socket is closed after this; SSE heartbeats (25 s by default) keep a live stream busy
CONNECTION_TIMEOUT_MS = 120_000

_SHARE_TOKEN = re.compile(r"^((?:/api)?/s/)[^/?#]+")

# a database error that says the text cannot be stored (a NUL character): the caller's own input
_UNSTORABLE_SQLSTATES = frozenset({"22021", "22P05"})


_QUERY_VALUE = re.compile(r"([^&=]*)=[^&]*")


def redact_share_token(url: str) -> str:
    """A share link's token is the credential for it, and it sits in the URL (`/s/<token>`, `/s/<token>/events`):
    the request log must not keep it."""
    path, sep, query = url.partition("?")
    path = _SHARE_TOKEN.sub(r"\1[redacted]", path)
    # query values can be personal (the admin user search puts an email in one): keep the names only
    return path + sep + _QUERY_VALUE.sub(r"\1=[redacted]", query) if sep else path


def is_unstorable_text(err: BaseException) -> bool:
    for e in (err, err.__cause__ or getattr(err, "cause", None)):
        code = getattr(e, "sqlstate", None) or getattr(e, "code", None)
        if isinstance(code, str) and code in _UNSTORABLE_SQLSTATES:
            return True
    return False


def host_of(origin: str) -> str | None:
    """The host (with port) an Origin header names; None for the opaque `null` origin or junk."""
    try:
        parts = urlsplit(origin)
        return parts.netloc or None
    except ValueError:
        return None


def error_answer(err: BaseException, log: Logger, route: str | None) -> tuple[int, dict[str, Any]]:
    """The status and body for a failed request. A server-side failure may carry driver or host details in its
    message: none of it goes to the client, and the error object itself is never logged (see safe_error)."""
    if isinstance(err, RequestValidationError):
        # never echo the caller's input (it can be a whole diagram) or the validator's context back
        issues = [
            {k: v for k, v in issue.items() if k not in ("input", "ctx")}
            for issue in json.loads(json.dumps(err.errors(), default=str))
        ]
        return 400, {"error": "invalid_request", "issues": issues}
    # text the database cannot store is the caller's own input, wherever a schema did not catch it first
    if is_unstorable_text(err):
        return 400, {"error": "invalid_request"}
    status = getattr(err, "status_code", None) or getattr(err, "statusCode", None) or 500
    if not isinstance(status, int):
        status = 500
    if status >= 500:
        log.error({"err": safe_error(err), "route": route}, "request failed")
        return status, {"error": "internal_error"}
    message = getattr(err, "detail", None) if isinstance(err, StarletteHTTPException) else str(err)
    return status, {"error": message}


class ApiShell:
    """Pure ASGI (not BaseHTTPMiddleware), so streams such as the live events are never buffered."""

    def __init__(self, app: Any, config: Config, log: Logger) -> None:
        self.app = app
        self.config = config
        self.log = log
        self.counter = 0
        self.web = config.web_dir is not None

    def _is_api(self, path: str) -> bool:
        return is_api_path(path) if self.web else True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        config = self.config
        self.counter += 1
        req_id = f"req-{self.counter}"
        scope.setdefault("state", {})["req_id"] = req_id
        token = request_id_var.set(req_id)
        ip_token = client_ip_var.set(client_ip(scope, self.config.trust_proxy))
        method = scope["method"]
        path = scope["path"]
        url = path + (("?" + scope["query_string"].decode("latin-1")) if scope.get("query_string") else "")
        is_api = self._is_api(path)
        ip = client_ip(scope, config.trust_proxy)
        protocol = request_protocol(scope, config.trust_proxy)
        log = self.log.child(reqId=req_id)
        started = time.perf_counter()
        status_sent = 0

        def request_fields() -> dict[str, Any]:
            return {
                "method": method,
                "url": redact_share_token(url),
                "host": header(scope, "host"),
                "remoteAddress": ip,
                "remotePort": (scope.get("client") or (None, None))[1],
            }

        log.info({"req": request_fields()}, "incoming request")
        scope["state"]["log"] = log
        scope["state"]["client_ip"] = ip
        scope["state"]["protocol"] = protocol

        async def send_with_headers(message: MutableMapping[str, Any]) -> None:
            nonlocal status_sent
            if message["type"] == "http.response.start":
                status_sent = message["status"]
                headers: list[tuple[bytes, bytes]] = list(message.get("headers", []))
                present = {k.lower() for k, _ in headers}

                def put(name: str, value: str, *, replace: bool = True) -> None:
                    key = name.encode()
                    if key in present:
                        if not replace:
                            return
                        headers[:] = [(k, v) for k, v in headers if k.lower() != key]
                    headers.append((key, value.encode("latin-1")))
                    present.add(key)

                if is_api:
                    for name, value in API_SECURITY_HEADERS.items():
                        put(name, value)
                    for name, value in hsts_headers(protocol, config.cookie_secure).items():
                        put(name, value)
                    # answers carry sessions, tokens and diagrams: no cache keeps a copy
                    # (a route that sets its own cache-control, like the event stream, keeps it)
                    put("cache-control", "no-store", replace=False)
                    if config.cors_origin:
                        put("access-control-allow-origin", config.cors_origin)
                        put("access-control-allow-credentials", "true")
                        put("access-control-allow-methods", "GET,POST,PUT,PATCH,DELETE,OPTIONS")
                        put("access-control-allow-headers", "content-type,content-encoding")
                        # the editor reads these from the activity export
                        put("access-control-expose-headers", "x-row-count,x-truncated,content-disposition")
                        put("vary", "origin")
                else:
                    # a page already carries its own policy, with its nonce
                    for name, value in WEB_SECURITY_HEADERS.items():
                        put(name, value, replace=False)
                    for name, value in hsts_headers(protocol, config.cookie_secure).items():
                        put(name, value)
                message["headers"] = headers
            await send(message)

        async def finish(response: JSONResponse) -> None:
            await response(scope, receive, send_with_headers)

        try:
            if is_api:
                if config.cors_origin and method == "OPTIONS":
                    await finish(JSONResponse(None, status_code=204))
                    return
                # The session cookie is SameSite=Lax; this is the second line against a page on another site making
                # the browser send a changing request: one that names its Origin must name this API's own editor
                # (CORS_ORIGIN) or, with none set, this host. Requests with no Origin (scripts, curl) are not a
                # browser's doing.
                origin = header(scope, "origin")
                if method in MUTATING_METHODS and origin is not None:
                    allowed = (
                        origin == config.cors_origin if config.cors_origin else host_of(origin) == header(scope, "host")
                    )
                    if not allowed:
                        await finish(JSONResponse({"error": "bad_origin"}, status_code=403))
                        return
            # the API's bodies are held to BODY_LIMIT_KB, or the limit the route sets (see lib/body_limit)
            await self.app(scope, limited(receive, scope, config.body_limit) if is_api else receive, send_with_headers)
        except Exception as err:
            status, body = error_answer(err, log, scope.get("route") and getattr(scope["route"], "path", None))
            if status_sent:
                # the answer is already on its way: all that is left is to say so
                log.error({"err": safe_error(err)}, "request failed after the response started")
                raise
            await finish(JSONResponse(body, status_code=status))
        finally:
            request_id_var.reset(token)
            client_ip_var.reset(ip_token)
            log.info(
                {
                    "res": {"statusCode": status_sent},
                    "responseTime": round((time.perf_counter() - started) * 1000, 3),
                },
                "request completed",
            )


class QbaseApp(FastAPI):
    """The FastAPI app, with what the rest of the server shares: the config, the database and the logger."""

    config: Config
    db: Db
    log: Logger
    owns_db: bool
    qauth: QauthClient
    counters: Counters
    user_limit: RequestHook
    guards: Any
    step_up: Any
    snapshots: SnapshotCache
    outbound_limit: RequestHook
    introspector_factory: Any
    open_streams: set[Any]

    def __await__(self) -> Any:
        """`await create_app(...)` works as well as `create_app(...)`: the app is ready when it is made."""

        async def ready() -> QbaseApp:
            return self

        return ready().__await__()

    async def close(self) -> None:
        """Closes what the app opened (the QAuth client, the database pool unless the caller passed its own)."""
        self.snapshots.close()
        closer = getattr(self.qauth, "close", None)
        if closer is not None:
            await closer()
        if self.owns_db:
            await self.db.close()


def create_app(
    config: Config | dict[str, Any],
    db: Db | None = None,
    *,
    log_stream: TextIO | None = None,
    qauth: Any = None,
    user_rate_limit: int = USER_RATE_LIMIT,
) -> QbaseApp:
    # the per-user allowance is not an environment setting: a caller that wants another one puts it in the config
    settings = dict(config)
    user_rate_limit = settings.pop("user_rate_limit", user_rate_limit)
    if not isinstance(config, Config):
        config = Config(**settings)
    owns_db = db is None
    if db is None:
        db = create_db(
            config.database_url,
            pool_max=config.db_pool_max,
            statement_timeout_seconds=config.db_statement_timeout_seconds,
        )
    log = Logger(config.log_level, log_stream)
    app = QbaseApp(title="QBase", docs_url=None, redoc_url=None, openapi_url=None)
    app.config, app.db, app.log, app.owns_db = config, db, log, owns_db
    app.qauth = (
        qauth
        if qauth is not None
        else create_qauth_client(qauth_url=config.qauth_url, qauth_client_id=config.qauth_client_id)
    )
    app.state.user_rate_limit = user_rate_limit
    # rate limits and lockouts count here, in Postgres, so they hold across server processes
    app.counters = create_counters(
        db, lambda err: log.warn({"err": safe_error(err)}, "shared counters unavailable; counting in this process")
    )
    # one set of failure counters, so a lockout reached through one door holds at the others
    app.guards = create_auth_guards(config, app.counters)
    app.step_up = create_step_up(db=db, config=config, guards=app.guards, qauth=app.qauth)
    # the latest snapshot of a diagram, shared for a moment by the live viewers of its links
    app.snapshots = create_snapshot_cache(db)
    # introspection and manual drift checks draw from one allowance per user; the introspector factory is set by the server
    app.outbound_limit = shared_user_limit(config.outbound_rate_limit, 60_000, "outbound")
    app.introspector_factory = create_introspector_factory(config)
    # every open event stream's close, so shutting the app down ends them: an open stream would otherwise keep the server
    # from closing for ever
    app.open_streams = set()
    # every signed-in call draws on one allowance per user
    app.user_limit = shared_user_limit(user_rate_limit, 60_000, "user")
    # the values the HTTP server is started with (see __main__): uvicorn's timeout_keep_alive is the socket timeout
    app.state.http_timeouts = {
        "connection_ms": CONNECTION_TIMEOUT_MS,
        "request_ms": REQUEST_TIMEOUT_MS,
        "socket_ms": CONNECTION_TIMEOUT_MS,
    }

    # the feature routers mount under this prefix as the phases of step 3 add them ("/api" with the editor, else "")
    prefix = API_PREFIX if config.web_dir else ""
    app.state.api_prefix = prefix

    @app.get("/health", include_in_schema=False)
    async def health(request: Request) -> JSONResponse:
        # answers ok only when the database does: a server that cannot reach it is not healthy, whatever its own
        # process is doing
        try:
            await asyncio.wait_for(db.fetchval("select 1"), HEALTH_DB_TIMEOUT_SECONDS)
        except Exception as err:
            log.warn({"err": safe_error(err)}, "health check: the database did not answer")
            return JSONResponse({"ok": False}, status_code=503)
        return JSONResponse({"ok": True})

    @app.exception_handler(Respond)
    async def respond(request: Request, err: Respond) -> Any:
        return err.response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, err: StarletteHTTPException) -> JSONResponse:
        if err.status_code in (404, 405):
            # Fastify answers an unknown route, and a known path with an unknown method, with its own 404 body
            return JSONResponse(not_found(request.method, request.url.path), status_code=404)
        status, body = error_answer(err, log, None)
        return JSONResponse(body, status_code=status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, err: RequestValidationError) -> JSONResponse:
        status, body = error_answer(err, log, None)
        return JSONResponse(body, status_code=status)

    api = APIRouter(prefix=prefix, dependencies=[Depends(api_prehandler)])
    api.include_router(auth_router(config.auth_rate_limit), prefix="/auth")
    api.include_router(admin_router(), prefix="/admin")
    api.include_router(projects_router(), prefix="/projects")
    api.include_router(diagrams_router(config), prefix="/diagrams")
    api.include_router(share_management_router(config), prefix="/diagrams")
    api.include_router(drift_router(config), prefix="/diagrams")
    api.include_router(introspect_router(config), prefix="/introspect")
    api.include_router(lint_router(config))
    api.include_router(public_share_router(config), prefix="/s")
    api.include_router(members_router(), prefix="/diagrams")
    app.include_router(api)

    if config.web_dir:
        app.include_router(web_router(config.web_dir, cookie_secure=config.cookie_secure))

    app.add_middleware(ApiShell, config=config, log=log)
    return app
