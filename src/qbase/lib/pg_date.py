"""Port of node-reference:server/src/lib/pg-date.ts: a date taken from a request, bounded to what Postgres can store.

Postgres timestamps run from 4713 BC to 294276 AD. A value past the edge makes the query fail with a 500, so it is
refused as a bad request. (Python's datetime stops at year 1 and 9999, well inside that.)"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any


def pg_date(value: Any) -> datetime:
    """`z.coerce.date()`: a date string (ISO 8601) or a number of milliseconds since 1970; anything else is invalid."""
    try:
        if isinstance(value, bool):
            raise ValueError
        if isinstance(value, int | float):
            return datetime.fromtimestamp(value / 1000, tz=UTC)
        if isinstance(value, str):
            text = value.strip().replace("Z", "+00:00").replace("z", "+00:00")
            parsed = datetime.fromisoformat(text)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
    except (ValueError, OverflowError, OSError) as err:
        raise ValueError("Invalid input: expected date, received Date") from err
    raise ValueError("Invalid input: expected date")
