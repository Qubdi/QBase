"""What every API call goes through before its route (Fastify's `preHandler` hooks): who is asking (the session), whether
QAuth still has that person signed in, and the one allowance per signed-in user that all routes draw from."""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import format_datetime
from types import SimpleNamespace
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from qbase_server.auth.qauth_session import qauth_session_alive
from qbase_server.auth.sessions import (
    SECURE_SESSION_COOKIE,
    SESSION_COOKIE,
    get_session_user,
    is_secure_request,
    session_token_of,
)
from qbase_server.lib.rate_key import address_key
from qbase_server.lib.respond import fail

USER_RATE_WINDOW_MS = 60_000


def cookie_secure(request: Request) -> bool:
    return is_secure_request(request.state.protocol, request.app.config.cookie_secure)


def session_token(request: Request) -> str | None:
    return session_token_of(request.cookies, cookie_secure(request))


def set_cookie_header(name: str, value: str, expires: datetime, secure: bool) -> str:
    """The Set-Cookie text Fastify's cookie plugin wrote: `Path=/; Expires=...; HttpOnly; Secure; SameSite=Lax`."""
    return (
        f"{name}={value}; Path=/; Expires={format_datetime(expires.astimezone(UTC), usegmt=True)}; HttpOnly"
        + ("; Secure" if secure else "")
        + "; SameSite=Lax"
    )


def clear_cookie_header(name: str, secure: bool) -> str:
    return f"{name}=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT" + ("; Secure" if secure else "")


def add_session_cookie(response: Response, token: str, expires: datetime, secure: bool) -> None:
    # over https the cookie takes the `__Host-` name (a browser only keeps that one when it is Secure, Path=/ and has no
    # Domain); over plain http it cannot, so it keeps the plain name
    response.headers.append(
        "set-cookie", set_cookie_header(SECURE_SESSION_COOKIE if secure else SESSION_COOKIE, token, expires, secure)
    )
    # a plain-named cookie from before the prefix would otherwise sit beside the new one for the rest of its life
    if secure:
        response.headers.append("set-cookie", clear_cookie_header(SESSION_COOKIE, secure))


class _HookReply:
    """The reply object a `shared_user_limit` hook talks to; what it was told becomes the response."""

    def __init__(self) -> None:
        self.status = 200
        self.headers: dict[str, str] = {}
        self.body: Any = None
        self.sent = False

    def code(self, status: int) -> _HookReply:
        self.status = status
        return self

    def header(self, name: str, value: Any) -> _HookReply:
        self.headers[name] = str(value)
        return self

    def send(self, body: Any) -> _HookReply:
        self.body, self.sent = body, True
        return self


async def api_prehandler(request: Request) -> None:
    """Sets `request.state.user` (None when nobody is signed in), asks QAuth now and then whether the person is still
    signed in there, and counts the call against the user's allowance."""
    app = request.app
    config = app.config
    token = session_token(request)
    user = await get_session_user(app.db, token, config.session_idle_days * 86_400)
    if user and token and not await qauth_session_alive(app.db, config, app.qauth, token):
        user = None
    request.state.user = user
    # Every signed-in call draws on one allowance per user. Counting waits for the session lookup above, so only a real
    # user is counted (a made-up cookie adds nothing); the routes open to anyone have limits of their own.
    if user:
        hook_request = SimpleNamespace(
            user=user,
            cookies=request.cookies,
            ip=request.state.client_ip,
            protocol=request.state.protocol,
            server=app,
        )
        reply = _HookReply()
        await app.user_limit(hook_request, reply)
        if reply.sent:
            raise fail(reply.status, reply.body, reply.headers)


def current_user(request: Request) -> dict[str, Any] | None:
    user: dict[str, Any] | None = getattr(request.state, "user", None)
    return user


def require_user(request: Request) -> dict[str, Any]:
    """The signed-in user, or the 401 every route that needs one answers."""
    user = current_user(request)
    if user is None:
        raise fail(401, {"error": "unauthorized"})
    return user


def _ms_long(ms: float) -> str:
    """The `ms` package's long format, as the rate-limit plugin put it in its message ("1 minute", "30 seconds")."""
    for unit, size in (("minute", 60_000), ("second", 1000)):
        if ms >= size:
            n = round(ms / size)
            return f"{n} {unit}{'s' if ms >= size * 1.5 else ''}"
    return f"{round(ms)} ms"


def address_limit(max_calls: int, window_ms: int = 60_000):  # type: ignore[no-untyped-def]
    """A route dependency: at most `max_calls` calls a minute per client address on this route (the rate-limit plugin's
    per-route limit), counted in the shared counters so it holds across server processes."""

    async def limit(request: Request) -> None:
        route = request.scope["route"].path if request.scope.get("route") else request.url.path
        key = f"ip:{request.method}:{route}:{address_key(request.state.client_ip)}"
        result = await request.app.counters.hit(key, window_ms)
        if result["count"] > max_calls:
            wait = max(1, -(-result["resetInMs"] // 1000))
            raise fail(
                429,
                {"error": f"Rate limit exceeded, retry in {_ms_long(result['resetInMs'])}"},
                {"retry-after": str(wait)},
            )

    return limit


def json_with_cookie(body: Any, token: str, expires: datetime, secure: bool, status: int = 200) -> JSONResponse:
    response = JSONResponse(body, status_code=status)
    add_session_cookie(response, token, expires, secure)
    return response


async def enforce_user_limit(request: Request, hook: Any) -> None:
    """Draws one call from a `shared_user_limit` allowance for the signed-in user; answers 429 when it is used up."""
    hook_request = SimpleNamespace(
        user=request.state.user,
        cookies=request.cookies,
        ip=request.state.client_ip,
        protocol=request.state.protocol,
        server=request.app,
    )
    hook_reply = _HookReply()
    await hook(hook_request, hook_reply)
    if hook_reply.sent:
        raise fail(hook_reply.status, hook_reply.body, hook_reply.headers)
