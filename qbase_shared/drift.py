"""Port of web/shared/drift.ts: what a set of changes between a diagram and its database means (category, severity), the
drift items of a report and the signature that tells whether the same drift was found again."""

from __future__ import annotations

import json
import struct
from typing import Any

from qbase_shared.change_text import describe_change
from qbase_shared.js import locale_key, utf16_key

Change = dict[str, Any]
SEVERITY_RANK = {"breaking": 0, "warning": 1, "info": 2}


def classify_change(c: Change) -> dict[str, str]:
    kind = c["kind"]
    if kind == "table_added":
        return {"category": "only_in_database", "severity": "info"}
    if kind == "table_removed":
        # the table is gone from the database but code may still use it
        return {"category": "only_in_diagram", "severity": "breaking"}
    if kind == "table_comment_changed":
        return {"category": "differs", "severity": "info"}
    if kind == "column_added":
        col = c["column"]
        # a required column without a default breaks every existing writer
        required = not col["nullable"] and col["default"] is None and not col["identity"]
        return {"category": "only_in_database", "severity": "breaking" if required else "warning"}
    if kind == "column_removed":
        return {"category": "only_in_diagram", "severity": "breaking"}
    if kind == "column_changed":
        fields = [f["field"] for f in c["changes"]]
        if "type" in fields:
            return {"category": "differs", "severity": "breaking"}
        only_minor = all(f in ("comment", "default") for f in fields)
        return {"category": "differs", "severity": "info" if only_minor else "warning"}
    if kind == "index_added":
        return {"category": "only_in_database", "severity": "info"}
    if kind == "index_removed":
        return {"category": "only_in_diagram", "severity": "warning" if c["index"]["unique"] else "info"}
    if kind == "relationship_added":
        return {"category": "only_in_database", "severity": "info"}
    if kind == "relationship_removed":
        return {"category": "only_in_diagram", "severity": "warning"}
    return {"category": "differs", "severity": "warning"}


def to_drift_items(changes: list[Change]) -> list[dict[str, Any]]:
    """Classified, most serious first, stable within a severity."""
    items = [
        {
            "id": c["id"],
            "kind": c["kind"],
            **classify_change(c),
            "summary": describe_change(c),
            "change": c,
        }
        for c in changes
    ]
    return sorted(items, key=lambda i: (SEVERITY_RANK[i["severity"]], locale_key(i["id"])))


def count_by_severity(items: list[dict[str, Any]]) -> dict[str, int]:
    counts = {"breaking": 0, "warning": 0, "info": 0}
    for i in items:
        counts[i["severity"]] += 1
    return counts


def worst_severity(items: list[dict[str, Any]]) -> str | None:
    if not items:
        return None
    worst = "info"
    for i in items:
        if SEVERITY_RANK[i["severity"]] < SEVERITY_RANK[worst]:
            worst = i["severity"]
    return worst


def _json_scalar(value: Any) -> str:
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e21:
        return str(int(value))
    return json.dumps(value, ensure_ascii=False)


def _stable_text(value: Any) -> str:
    """JSON with object keys in a fixed order, so equal values give equal text."""
    if isinstance(value, list):
        return "[" + ",".join(_stable_text(v) for v in value) + "]"
    if isinstance(value, dict):
        keys = sorted(value, key=utf16_key)
        return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{_stable_text(value[k])}" for k in keys) + "}"
    return _json_scalar(value)


def _i32(x: int) -> int:
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x >= 0x80000000 else x


def _imul(a: int, b: int) -> int:
    return _i32(_i32(a) * _i32(b))


def _base36(n: int) -> str:
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while True:
        n, rem = divmod(n, 36)
        out = digits[rem] + out
        if n == 0:
            return out


def _short_hash(text: str) -> str:
    """A short, stable, non-cryptographic hash of a string (cyrb53), over UTF-16 code units like the TypeScript."""
    h1, h2 = 0xDEADBEEF, 0x41C6CE57
    data = text.encode("utf-16-le", "surrogatepass")
    for (c,) in struct.iter_unpack("<H", data):
        h1 = _imul(_i32(h1) ^ c, 2654435761)
        h2 = _imul(_i32(h2) ^ c, 1597334677)
    h1 = _i32(
        _imul(_i32(h1) ^ ((h1 & 0xFFFFFFFF) >> 16), 2246822507)
        ^ _imul(_i32(h2) ^ ((h2 & 0xFFFFFFFF) >> 13), 3266489909)
    )
    h2 = _i32(
        _imul(_i32(h2) ^ ((h2 & 0xFFFFFFFF) >> 16), 2246822507)
        ^ _imul(_i32(h1) ^ ((h1 & 0xFFFFFFFF) >> 13), 3266489909)
    )
    return _base36(4294967296 * (2097151 & h2) + (h1 & 0xFFFFFFFF))


def drift_signature(items: list[dict[str, Any]]) -> str:
    """Identifies a particular set of differences. Two runs with the same signature found the same drift, so a
    notification is not repeated and a dismissal stays dismissed. An item's details are part of it (when it carries
    them): a column that changed type again is new drift even though its id is the same."""
    parts = [
        f"{i['severity'][0]}:{i['id']}" + (f":{_short_hash(_stable_text(i['change']))}" if i.get("change") else "")
        for i in items
    ]
    return "|".join(sorted(parts, key=utf16_key))


def rename_hints(renames: list[dict[str, Any]]) -> list[str]:
    return [
        f"{r['from']} may have been renamed to {r['to']}"
        if r["entity"] == "table"
        else f"{r['tableKey']}.{r['from']} may have been renamed to {r['to']}"
        for r in renames
    ]
