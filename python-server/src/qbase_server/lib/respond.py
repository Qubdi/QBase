"""A route answers early with a ready response (what Fastify's `return reply.code(..).send(..)` did from a hook or a
helper): raise `Respond(response)`; the app's handler returns it as the answer."""

from __future__ import annotations

from typing import Any

from fastapi.responses import JSONResponse, Response


class Respond(Exception):
    def __init__(self, response: Response) -> None:
        super().__init__(f"answered {response.status_code}")
        self.response = response


def reply(status: int, body: Any, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(body, status_code=status, headers=headers)


def fail(status: int, body: Any, headers: dict[str, str] | None = None) -> Respond:
    """`raise fail(403, {"error": "forbidden"})`."""
    return Respond(reply(status, body, headers))
