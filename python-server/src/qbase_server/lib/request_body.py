"""Reading and checking a request body the way the Fastify routes did (content types, the JSON parser's refusals, zod
schemas -> pydantic models). Routes read the body themselves, after they know who is asking: a missing session is
answered 401 whatever the body holds."""

from __future__ import annotations

import json
from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from qbase_server.lib.respond import fail


def _forbidden_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    # secure-json-parse: `__proto__`, and `constructor` holding a `prototype`, are refused outright
    if "__proto__" in out or (isinstance(out.get("constructor"), dict) and "prototype" in out["constructor"]):
        raise ValueError("Object contains forbidden prototype property")
    return out


async def read_json(request: Request) -> Any:
    """The body as a value (None when there is none). Content types as Fastify's defaults: application/json is parsed,
    text/plain is the string, anything else is refused with 415."""
    raw = await request.body()
    content_type = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    if not content_type:
        if not raw:
            return None
        raise fail(415, {"error": "Unsupported Media Type"})
    if content_type == "text/plain":
        return raw.decode("utf-8", errors="replace")
    if content_type != "application/json":
        raise fail(415, {"error": f"Unsupported Media Type: {content_type}"})
    if not raw:
        raise fail(400, {"error": "Body cannot be empty when content-type is set to 'application/json'"})
    try:
        return json.loads(raw, object_pairs_hook=_forbidden_keys)
    except ValueError as err:
        if "forbidden prototype" in str(err):
            raise fail(400, {"error": "Object contains forbidden prototype property"}) from err
        raise fail(400, {"error": "Body is not valid JSON but content-type is set to 'application/json'"}) from err


def check[M: BaseModel](model: type[M], value: Any) -> M:
    """Validates a value against a model; what does not fit is a 400 `invalid_request` (RequestValidationError)."""
    try:
        return model.model_validate(value)
    except ValidationError as err:
        raise RequestValidationError(err.errors()) from err


async def body_of[M: BaseModel](request: Request, model: type[M]) -> M:
    return check(model, await read_json(request))
