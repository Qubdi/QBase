"""Port of node-reference:server/src/audit/export.ts: the audit log as a CSV file, for the same filters as the Activity list."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from qbase_server.audit.activity import ActivityQuery, decode_cursor, list_activity
from qbase_server.db.client import Db
from qbase_server.lib.respond import iso

# the most rows one export holds; a log that long is exported in date ranges
EXPORT_MAX_ROWS = 50_000
EXPORT_PAGE = 500

CSV_COLUMNS = ["time_utc", "who", "action", "diagram", "project", "target_user", "details"]

_FORMULA = re.compile(r"[=+\-@\t\r]")
_NEEDS_QUOTES = re.compile(r'[",\r\n]')


class ExportQuery(ActivityQuery):
    """The same filters as the Activity list; an export has no page or cursor (a given one is ignored)."""


def export_filters(q: dict[str, Any] | ActivityQuery) -> dict[str, Any]:
    """The filters an export was cut with, for its audit row: only those that were set."""
    if isinstance(q, ActivityQuery):
        q = q.query()
    out: dict[str, Any] = {}
    for key in ("group", "action", "userId", "diagramId"):
        if q.get(key):
            out[key] = q[key]
    if q.get("from"):
        out["from"] = iso(q["from"])
    if q.get("to"):
        out["to"] = iso(q["to"])
    if q.get("saves") == "hide":
        out["saves"] = "hide"
    return out


def csv_cell(value: str | None) -> str:
    """One CSV cell. Quoted when it holds a comma, a quote or a line break. A cell that starts with = + - @ (or a tab or
    carriage return) would be run as a formula by a spreadsheet, and a diagram's title or a project's name is typed by
    people, so those get a leading apostrophe."""
    if value is None or value == "":
        return ""
    safe = f"'{value}" if _FORMULA.match(value) else value
    return '"' + safe.replace('"', '""') + '"' if _NEEDS_QUOTES.search(safe) else safe


def _row(cells: list[str | None]) -> str:
    return ",".join(csv_cell(c) for c in cells) + "\r\n"


def _row_of(item: dict[str, Any]) -> str:
    return _row(
        [
            iso(item["at"]),
            item["userEmail"],
            item["action"],
            item["diagramTitle"],
            item["projectName"],
            item["targetUserEmail"],
            # ids, names, roles: never an email, a token or a password (see AuditMeta)
            json.dumps(item["meta"], ensure_ascii=False, separators=(",", ":")) if item["meta"] else None,
        ]
    )


@dataclass
class ActivityCsv:
    # a byte-order mark first, so Excel reads the UTF-8 (Georgian, Cyrillic...) correctly
    csv: str
    rows: int
    # more rows matched than EXPORT_MAX_ROWS: the newest ones are here
    truncated: bool


async def export_activity_csv(db: Db, filters: dict[str, Any], max_rows: int = EXPORT_MAX_ROWS) -> ActivityCsv:
    """The audit log as CSV, newest first. It walks the log with the list's own keyset cursor, a few hundred rows at a time,
    so it costs the same however deep it goes, and stops at `max_rows`."""
    parts = ["﻿" + _row(list(CSV_COLUMNS))]
    rows = 0
    cursor: dict[str, Any] | None = None
    truncated = False
    while True:
        room = max_rows - rows
        page = await list_activity(db, {**filters, "limit": min(EXPORT_PAGE, room), "cursor": cursor})
        parts.extend(_row_of(item) for item in page["items"])
        rows += len(page["items"])
        if not page["nextCursor"]:
            break
        if rows >= max_rows:
            truncated = True
            break
        cursor = decode_cursor(page["nextCursor"])
        if not cursor:
            break
    return ActivityCsv("".join(parts), rows, truncated)
