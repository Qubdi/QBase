"""What a log line may say about a failed request (port of node-reference:server/src/lib/safe-error.ts).

A failed query's message carries the whole statement and every value it was run with ("Failed query: ... params:
<emails, tokens, diagram content>"), and the driver error under it can repeat a value too ("Key (email)=(...) already
exists", "invalid input syntax for type uuid: ..."). Logging the error object would put those values in the log, so
only the kind of failure goes in: names, codes, the constraint, and the traceback frames."""

from __future__ import annotations

import traceback
from typing import Any


def _text(value: Any) -> str | None:
    return value if isinstance(value, str) else None


def _is_query_error(err: BaseException) -> bool:
    # imported here: db.client imports nothing from this module, but keep the dependency one-way
    from qbase_server.db.client import QueryError

    return isinstance(err, QueryError) or str(err).startswith("Failed query:") or hasattr(err, "params")


def _frames_of(err: BaseException) -> str | None:
    """Where it failed: file, line and function of each frame, never the source line (it can hold a statement)."""
    if err.__traceback__ is None:
        return None
    frames = traceback.extract_tb(err.__traceback__)
    return "\n".join(f'  File "{f.filename}", line {f.lineno}, in {f.name}' for f in frames) or None


def safe_error(err: object) -> dict[str, Any]:
    if not isinstance(err, BaseException):
        return {"name": "NonError", "message": "a value that is not an Error was thrown"}
    cause = err.__cause__ or getattr(err, "cause", None)
    cause_fields: dict[str, Any] | None = None
    if isinstance(cause, BaseException):
        cause_fields = {"name": type(cause).__name__}
        for key in ("code", "constraint", "table"):
            value = _text(getattr(cause, key, None))
            if value is not None:
                cause_fields[key] = value
        # psycopg keeps the SQLSTATE in `sqlstate` and the rest under `diag`
        diag = getattr(cause, "diag", None)
        if "code" not in cause_fields and _text(getattr(cause, "sqlstate", None)):
            cause_fields["code"] = cause.sqlstate  # type: ignore[attr-defined]
        if diag is not None:
            for key, attr in (("constraint", "constraint_name"), ("table", "table_name")):
                if key not in cause_fields and _text(getattr(diag, attr, None)):
                    cause_fields[key] = getattr(diag, attr)
    # a query error's message is the statement and its values: only say what kind it was
    if _is_query_error(err):
        code = cause_fields.get("code") if cause_fields else None
        message = f"database query failed ({code})" if code else "database query failed"
    else:
        message = str(err)
    out: dict[str, Any] = {"name": type(err).__name__, "message": message}
    code = _text(getattr(err, "code", None))
    if code is not None:
        out["code"] = code
    if cause_fields is not None:
        out["cause"] = cause_fields
    frames = _frames_of(err)
    if frames is not None:
        out["stack"] = frames
    return out
