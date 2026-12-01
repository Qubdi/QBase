"""Reading and checking a request body the way the Fastify routes did (content types, the JSON parser's refusals, zod
schemas -> pydantic models). Routes read the body themselves, after they know who is asking: a missing session is
answered 401 whatever the body holds."""

from __future__ import annotations

import json
import zlib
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


def gunzip(raw: bytes, limit: int) -> bytes:
    """Lets a request body arrive gzipped (`Content-Encoding: gzip`). A browser caps the body of a request sent as the page
    closes at 64 KiB, and a diagram past that fits only once compressed. The inflated size is held to `limit`, the route's
    own body limit: a small file that expands to a huge one is refused as soon as it passes the limit, without being
    inflated further."""
    inflater = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
    try:
        data = inflater.decompress(raw, limit + 1)
    except zlib.error as err:
        # data that is not gzip is the sender's mistake, not a server error
        raise fail(400, {"error": str(err).split(": ", 1)[-1]}) from err
    if len(data) > limit or inflater.unconsumed_tail:
        raise fail(413, {"error": "Request body is too large"})
    if not inflater.eof:
        raise fail(400, {"error": "unexpected end of file"})
    return data


async def read_json(request: Request, *, gunzip_limit: int | None = None) -> Any:
    """The body as a value (None when there is none). Content types as Fastify's defaults: application/json is parsed,
    text/plain is the string, anything else is refused with 415. With `gunzip_limit` (a route that takes a whole diagram)
    the body may arrive gzipped, inflated up to that size."""
    raw = await request.body()
    if gunzip_limit is not None:
        encoding = (request.headers.get("content-encoding") or "").strip().lower()
        if encoding == "gzip":
            raw = gunzip(raw, gunzip_limit)
        elif encoding not in ("", "identity"):
            raise fail(415, {"error": "unsupported_encoding"})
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
    except RecursionError as err:
        # nested far deeper than any diagram is (Node's parser takes it, and the depth check then refuses it)
        raise RequestValidationError(
            [{"type": "value_error", "loc": ("body",), "msg": "content nests too deep", "input": None}]
        ) from err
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
