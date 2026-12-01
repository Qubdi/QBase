"""Port of node-reference:server/src/lib/hash.ts: the hash of a diagram's meaningful state, text and all, byte for byte what the Node
server computed (stored hashes must keep matching after the move)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from collections.abc import Iterator
from decimal import Decimal
from typing import Any

from qbase.shared.js import utf16_key

_SURROGATE = re.compile("[\ud800-\udfff]")

# levels of a diagram that are walked one step at a time; below them a subtree is hashed in one go
STEP_DEPTH = 3
# longest the event loop is held while hashing before it is handed back (seconds)
SLICE_SECONDS = 0.005
FLUSH_CHARS = 1 << 16


def js_number(x: float) -> str:
    """`JSON.stringify(x)` for a number: the shortest digits, in JavaScript's layout (no `.0`, exponent from 1e21 and
    below 1e-6)."""
    if x != x or x in (float("inf"), float("-inf")):
        return "null"
    if x == 0:
        return "0"
    sign = "-" if x < 0 else ""
    d = Decimal(repr(abs(x))).normalize()
    digits = "".join(str(i) for i in d.as_tuple().digits)
    k = len(digits)
    n = d.as_tuple().exponent + k  # type: ignore[operator]
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        mantissa = digits[0] + ("." + digits[1:] if k > 1 else "")
        out = f"{mantissa}e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + out


def _text(s: str) -> str:
    out = json.dumps(s, ensure_ascii=False)
    # JSON.stringify writes a lone surrogate as an escape
    return _SURROGATE.sub(lambda m: f"\\u{ord(m.group(0)):04x}", out) if _SURROGATE.search(out) else out


def _scalar(value: Any) -> str:
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, float):
        return js_number(value)
    if isinstance(value, int):
        return str(value)
    return _text(str(value))


def stable_stringify(value: Any) -> str:
    """JSON with object keys sorted recursively, so key order never changes the hash."""
    if isinstance(value, list):
        return "[" + ",".join(stable_stringify(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ",".join(f"{_text(k)}:{stable_stringify(value[k])}" for k in sorted(value, key=utf16_key)) + "}"
    return _scalar(value)


def _without_updated_at(content: Any) -> Any:
    if isinstance(content, dict):
        return {k: v for k, v in content.items() if k != "updatedAt"}
    return content


def diagram_hash(title: str, content: Any) -> str:
    """Hash of a diagram's meaningful state. The top-level `updatedAt` is ignored: a bare timestamp bump is not a change
    worth publishing."""
    text = stable_stringify({"title": title, "content": _without_updated_at(content)})
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _pieces(value: Any, depth: int) -> Iterator[str]:
    """The text `stable_stringify` gives, written piece by piece."""
    if not isinstance(value, dict | list) or depth >= STEP_DEPTH:
        yield stable_stringify(value)
        return
    if isinstance(value, list):
        yield "["
        for i, item in enumerate(value):
            if i > 0:
                yield ","
            yield from _pieces(item, depth + 1)
        yield "]"
        return
    keys = sorted(value, key=utf16_key)
    yield "{"
    for i, key in enumerate(keys):
        if i > 0:
            yield ","
        yield f"{_text(key)}:"
        yield from _pieces(value[key], depth + 1)
    yield "}"


async def diagram_fingerprint_async(title: str, content: Any) -> dict[str, Any]:
    """The hash of `diagram_hash` and, from the same walk, the size in bytes of the content as compact JSON (the keys
    sorted, `updatedAt` left out, the title included). It is what the size limits are checked against, stored with the
    diagram so no read has to turn a large jsonb back into text. The walk gives the event loop back every few
    milliseconds, so one large save does not hold up everyone else."""
    digest = hashlib.sha256()
    pending: list[str] = []
    pending_chars = 0
    size = 0
    slice_start = time.perf_counter()
    for piece in _pieces({"title": title, "content": _without_updated_at(content)}, 0):
        pending.append(piece)
        pending_chars += len(piece)
        if pending_chars < FLUSH_CHARS:
            continue
        data = "".join(pending).encode("utf-8")
        pending, pending_chars = [], 0
        size += len(data)
        digest.update(data)
        if time.perf_counter() - slice_start > SLICE_SECONDS:
            await asyncio.sleep(0)
            slice_start = time.perf_counter()
    data = "".join(pending).encode("utf-8")
    size += len(data)
    digest.update(data)
    return {"hash": digest.hexdigest(), "bytes": size}


async def diagram_hash_async(title: str, content: Any) -> str:
    return str((await diagram_fingerprint_async(title, content))["hash"])
