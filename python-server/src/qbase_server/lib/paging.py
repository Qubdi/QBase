"""Port of node-reference:server/src/lib/paging.ts: `?page=2&limit=10&q=text` for any list endpoint."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field, ValidationInfo, field_validator

MAX_PAGE_SIZE = 100
DEFAULT_PAGE_SIZE = 20
# How far down a list a request may skip. A deep OFFSET still reads every row it skips, and nobody pages through ten
# thousand rows: they narrow the search.
MAX_OFFSET = 10_000

_DECIMAL = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_HEX = re.compile(r"0[xX][0-9a-fA-F]+")


def _number(value: Any) -> Any:
    """`z.coerce.number()`: a query-string value read the way JavaScript's Number() reads it ('' is 0, text that is not
    a number is NaN, which the integer check then refuses)."""
    if isinstance(value, str):
        text = value.strip()
        if text == "":
            return 0
        if _HEX.fullmatch(text):
            return int(text, 16)
        if _DECIMAL.fullmatch(text):
            number = float(text)
            return int(number) if number.is_integer() else number
        return float("nan")
    return value


class PagingFields(BaseModel):
    # limit is read before page: the offset cap on page needs it
    limit: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)
    page: int = Field(default=1, ge=1)
    q: str | None = Field(default=None, max_length=100)

    @field_validator("limit", "page", mode="before")
    @classmethod
    def _coerce(cls, value: Any) -> Any:
        number = _number(value)
        if isinstance(number, float) and not number.is_integer():
            raise ValueError("Invalid input: expected int, received number")
        return number

    @field_validator("q", mode="before")
    @classmethod
    def _trim(cls, value: Any) -> Any:
        # trimmed before the length check; a blank search is no search
        return value.strip() if isinstance(value, str) else value

    @field_validator("q", mode="after")
    @classmethod
    def _blank(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("page", mode="after")
    @classmethod
    def _offset_cap(cls, page: int, info: ValidationInfo) -> int:
        """Refuses a page whose offset passes MAX_OFFSET (reported on `page`)."""
        limit = info.data.get("limit")
        if limit is not None and (page - 1) * limit > MAX_OFFSET:
            raise ValueError(f"page is too far down the list: skip at most {MAX_OFFSET} rows, or narrow the search")
        return page


# `?page=2&limit=10&q=text` for any list endpoint
PagingQuery = PagingFields


def offset_of(paging: Any) -> int:
    page, limit = (paging["page"], paging["limit"]) if isinstance(paging, dict) else (paging.page, paging.limit)
    return int((page - 1) * limit)


def page_of(items: list[Any], total: int, paging: Any) -> dict[str, Any]:
    page, limit = (paging["page"], paging["limit"]) if isinstance(paging, dict) else (paging.page, paging.limit)
    return {"items": items, "total": total, "page": page, "limit": limit}


def contains_pattern(text: str) -> str:
    """A case-insensitive "contains" pattern for ILIKE, with the wildcard characters in the search text escaped so "50%"
    means exactly that."""
    return "%" + re.sub(r"[\\%_]", lambda m: "\\" + m.group(0), text) + "%"
