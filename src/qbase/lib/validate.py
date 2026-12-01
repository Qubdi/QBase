"""Checks on request parameters that answer 400 `invalid_request` the way the zod schemas did."""

from __future__ import annotations

import re
from typing import Any

from fastapi.exceptions import RequestValidationError

# zod's uuid(): RFC 9562 versions 1-8 and variant bits, plus the nil and max UUIDs
_UUID = re.compile(
    r"(?:[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}|0{8}-0{4}-0{4}-0{4}-0{12}|f{8}-f{4}-f{4}-f{4}-f{12})",
    re.IGNORECASE,
)
# the looser shape the projects route tells a UUID from a slug by
UUID_SHAPE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.IGNORECASE)


def invalid(path: str, message: str) -> RequestValidationError:
    return RequestValidationError([{"type": "value_error", "loc": ("params", path), "msg": message, "input": None}])


def uuid_param(value: str, name: str = "id") -> str:
    if not _UUID.fullmatch(value):
        raise invalid(name, "Invalid UUID")
    return value


def text_param(value: str, name: str, *, min_length: int = 1, max_length: int = 200) -> str:
    if not (min_length <= len(value) <= max_length):
        raise invalid(name, f"Expected {min_length}..{max_length} characters")
    return value


def query_dict(raw: Any) -> dict[str, str]:
    return {k: v for k, v in dict(raw).items()}
