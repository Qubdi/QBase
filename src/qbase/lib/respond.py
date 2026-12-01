"""A route answers early with a ready response (what Fastify's `return reply.code(..).send(..)` did from a hook or a
helper): raise `Respond(response)`; the app's handler returns it as the answer.

JSON answers are written like Fastify's: a date is an ISO time with milliseconds and a `Z`."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi.responses import JSONResponse, Response


def iso(value: datetime) -> str:
    """`Date.prototype.toISOString()`: UTC, milliseconds (truncated), a trailing Z."""
    utc = value.astimezone(UTC)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def _encode(value: Any) -> Any:
    if isinstance(value, datetime):
        return iso(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


class ApiJSONResponse(JSONResponse):
    def render(self, content: Any) -> bytes:
        return json.dumps(content, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=_encode).encode(
            "utf-8"
        )


class Respond(Exception):
    def __init__(self, response: Response) -> None:
        super().__init__(f"answered {response.status_code}")
        self.response = response


def reply(status: int, body: Any, headers: dict[str, str] | None = None) -> ApiJSONResponse:
    return ApiJSONResponse(body, status_code=status, headers=headers)


def no_content() -> Response:
    """204: no body at all (a JSON `null` would be a body)."""
    return Response(status_code=204)


def fail(status: int, body: Any, headers: dict[str, str] | None = None) -> Respond:
    """`raise fail(403, {"error": "forbidden"})`."""
    return Respond(reply(status, body, headers))
