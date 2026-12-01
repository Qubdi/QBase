"""Port of node-reference:server/src/lib/pg-errors.ts: what a Postgres error code says about a failed write.

The error may be the driver's own (a `sqlstate`/`code` attribute) or a dict in the TypeScript shape (`{"code", "cause"}`);
the code is looked for on the error and up to two causes down."""

from __future__ import annotations

from typing import Any


def _code_of(err: Any) -> Any:
    if isinstance(err, dict):
        return err.get("code")
    return getattr(err, "sqlstate", None) or getattr(err, "pgcode", None)


def _cause_of(err: Any) -> Any:
    if isinstance(err, dict):
        return err.get("cause")
    return getattr(err, "__cause__", None) or getattr(err, "cause", None) or getattr(err, "orig", None)


def has_pg_code(err: Any, code: str) -> bool:
    e = err
    for _ in range(3):
        if e is None:
            return False
        if isinstance(e, dict | BaseException) and isinstance(_code_of(e), str) and _code_of(e) == code:
            return True
        e = _cause_of(e) if isinstance(e, dict | BaseException) else None
    return False


def is_unique_violation(err: Any) -> bool:
    """A unique constraint rejected a write (23505): the loser of a race gets a 409, not a 500."""
    return has_pg_code(err, "23505")


def is_foreign_key_violation(err: Any) -> bool:
    """A foreign key rejected a write: `on delete restrict` reports 23001, the other rules 23503."""
    return has_pg_code(err, "23503") or has_pg_code(err, "23001")


def is_unstorable_text(err: Any) -> bool:
    """Postgres refused text it cannot store (a NUL character): the caller's own input, so 400."""
    return has_pg_code(err, "22021") or has_pg_code(err, "22P05")
