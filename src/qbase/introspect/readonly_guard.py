"""Introspection must never change the target database.

Port of node-reference:server/src/introspect/readonly-guard.ts. Every query a driver sends is checked twice before it leaves: it must
be one of the fixed queries the driver registered (query_allowlist, the primary control), and it must pass
assert_read_only_sql (a denylist kept as defence in depth), on top of the database-level protections.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping


class UnsafeSqlError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(f"Refusing to run non read-only SQL: {reason}")


# SELECT INTO creates tables on SQL Server; EXEC runs arbitrary procedures.
FORBIDDEN = [
    "insert", "update", "delete", "merge", "drop", "alter", "create", "truncate", "grant", "revoke",
    "exec", "execute", "call", "copy", "into", "vacuum", "reindex", "cluster", "lock", "set",
    "begin", "commit", "rollback", "declare", "backup", "restore", "shutdown", "kill", "dbcc",
    "openrowset", "opendatasource", "xp_cmdshell", "xp_dirtree", "xp_fileexist", "xp_subdirs",
    "xp_regread", "sp_executesql", "sp_oacreate", "sp_oamethod", "pg_sleep", "pg_read_file",
    "pg_read_binary_file", "pg_ls_dir", "pg_stat_file", "lo_import", "lo_export", "dblink",
    # functions that change the session or the server, or hold it up
    "set_config", "pg_terminate_backend", "pg_cancel_backend", "pg_reload_conf", "pg_rotate_logfile",
    "pg_switch_wal", "pg_create_restore_point", "pg_advisory_lock", "pg_advisory_xact_lock",
    "pg_advisory_lock_shared", "pg_advisory_xact_lock_shared", "pg_notify", "pg_sleep_for",
    "pg_sleep_until", "pg_logical_emit_message", "pg_read_server_files", "nextval", "setval",
    "waitfor", "dblink_exec",
]  # fmt: skip

# lo_* is every large-object function. ASCII, as JavaScript's \b and \w are.
_FORBIDDEN_RE = re.compile(r"\b(" + "|".join(FORBIDDEN) + r"|lo_\w+)\b", re.IGNORECASE | re.ASCII)
_STARTS_RE = re.compile(r"^(select|with)\b", re.IGNORECASE | re.ASCII)
_WORD_RE = re.compile(r"\w", re.ASCII)
_DOLLAR_NEXT_RE = re.compile(r"[$A-Za-z_]")
_E_PREFIX_RE = re.compile(r"(^|[^\w])[eE]\Z", re.ASCII)
_TRAILING_SEMI_RE = re.compile(r";\s*\Z")


def strip_sql_noise(sql: str) -> str:
    """Removes comments and the *contents* of string literals / quoted identifiers."""
    out: list[str] = []
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""
        if ch == "-" and nxt == "-":
            while i < n and sql[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "*":
            end = sql.find("*/", i + 2)
            if end == -1:
                raise UnsafeSqlError("unterminated comment")
            i = end + 2
            out.append(" ")
            continue
        # $$ and $tag$ open a dollar-quoted string this scanner does not read, so a ';' or a keyword inside it would
        # go unseen: refuse it ($1 is a parameter, and a '$' inside a word is part of its name)
        prev = sql[i - 1] if i > 0 else ""
        if ch == "$" and not (prev and _WORD_RE.match(prev)) and nxt and _DOLLAR_NEXT_RE.match(nxt):
            raise UnsafeSqlError("dollar-quoted text")
        if ch in ("'", '"', "["):
            close = "]" if ch == "[" else ch
            # E'...' (PostgreSQL) lets a backslash escape the next character, quote included; elsewhere a backslash
            # is plain text
            escapes = ch == "'" and _E_PREFIX_RE.search(sql[max(0, i - 2) : i]) is not None
            j = i + 1
            while True:
                if j >= n:
                    raise UnsafeSqlError("unterminated quoted text")
                if escapes and sql[j] == "\\":
                    j += 2
                    continue
                if sql[j] == close:
                    # a doubled quote is an escaped quote, not the end
                    if close != "]" and j + 1 < n and sql[j + 1] == close:
                        j += 2
                        continue
                    break
                j += 1
            out.append(f"{ch}x{close}")
            i = j + 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def assert_read_only_sql(sql: str) -> None:
    cleaned = _TRAILING_SEMI_RE.sub("", strip_sql_noise(sql).strip(), count=1)
    if cleaned == "":
        raise UnsafeSqlError("empty statement")
    if ";" in cleaned:
        raise UnsafeSqlError("multiple statements")
    if not _STARTS_RE.match(cleaned):
        raise UnsafeSqlError("must start with SELECT or WITH")
    hit = _FORBIDDEN_RE.search(cleaned)
    if hit:
        raise UnsafeSqlError(f'contains "{hit.group(1).lower()}"')


def _normalised(sql: str) -> str:
    return re.sub(r"\s+", " ", sql).strip()


def _digest(sql: str) -> str:
    return hashlib.sha256(_normalised(sql).encode("utf8", "surrogatepass")).hexdigest()


def query_allowlist(queries: Mapping[str, str]) -> Callable[[str], None]:
    """Builds the check for one driver. Only the exact text of its fixed queries (whitespace aside) is accepted;
    anything else, however harmless it looks, is refused. The text also has to pass assert_read_only_sql."""
    allowed = {_digest(q) for q in queries.values()}

    def check(sql: str) -> None:
        if _digest(sql) not in allowed:
            raise UnsafeSqlError("not a registered introspection query")
        assert_read_only_sql(sql)

    return check
