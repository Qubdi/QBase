"""The request body size limit (Fastify's `bodyLimit`).

Every API request is held to `BODY_LIMIT_KB`; a route that takes more (a diagram save: `DIAGRAM_BODY_LIMIT_MB`, the lint
route: 5 MiB) raises its own limit with `body_limit(n)` as a dependency. The limit is checked when the route reads the
body, so what is answered before that (a missing session: 401) stays ahead of it, as with Fastify. A declared
`Content-Length` over the limit is refused without reading a byte; a body without one (chunked) is counted as it
arrives and refused at the limit."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, MutableMapping
from typing import Any

from fastapi import Request

Receive = Callable[[], Awaitable[MutableMapping[str, Any]]]


class BodyTooLarge(Exception):
    status_code = 413

    def __init__(self) -> None:
        super().__init__("Request body is too large")


def body_limit(limit: int) -> Callable[[Request], None]:
    """A route dependency: this route takes bodies up to `limit` bytes."""

    def set_limit(request: Request) -> None:
        request.scope.setdefault("state", {})["body_limit"] = limit

    return set_limit


def limited(receive: Receive, scope: MutableMapping[str, Any], default: int) -> Receive:
    """`receive` that raises BodyTooLarge once the body passes the route's limit (the default until a route sets it)."""
    seen = 0
    checked_length = False

    def limit() -> int:
        return int(scope.get("state", {}).get("body_limit", default))

    async def receive_limited() -> MutableMapping[str, Any]:
        nonlocal seen, checked_length
        if not checked_length:
            checked_length = True
            for name, value in scope.get("headers", []):
                if name == b"content-length":
                    try:
                        declared = int(value)
                    except ValueError:
                        break
                    if declared > limit():
                        raise BodyTooLarge
                    break
        message = await receive()
        if message["type"] == "http.request":
            seen += len(message.get("body", b""))
            if seen > limit():
                raise BodyTooLarge
        return message

    return receive_limited


class RequestTimeout(Exception):
    status_code = 408

    def __init__(self) -> None:
        super().__init__("Request timeout")


def with_deadline(receive: Receive, seconds: float) -> Receive:
    """`receive` that raises RequestTimeout when the whole body has not arrived `seconds` after the first read: a client that
    trickles a body in cannot hold a request open for ever. Once the body is in, reads (the disconnect watch of a live
    stream) are not timed."""
    started: float | None = None
    complete = False

    async def receive_in_time() -> MutableMapping[str, Any]:
        nonlocal started, complete
        if complete:
            return await receive()
        now = time.monotonic()
        started = now if started is None else started
        remaining = started + seconds - now
        if remaining <= 0:
            raise RequestTimeout
        try:
            message = await asyncio.wait_for(receive(), remaining)
        except TimeoutError as err:
            raise RequestTimeout from err
        if message["type"] != "http.request" or not message.get("more_body", False):
            complete = True
        return message

    return receive_in_time
