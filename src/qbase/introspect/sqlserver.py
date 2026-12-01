"""Port of node-reference:server/src/introspect/sqlserver.ts: reads a SQL Server catalog into the metadata the importer expects.

The driver is pyodbc over Microsoft's ODBC Driver 18 (owner's decision). Every query is one of the fixed texts below
(checked by the allowlist and the denylist before it leaves). The ODBC driver opens its own socket, so the wire goes
through a one-shot loopback relay (the one PostgreSQL uses) that

  * dials only the address the net guard vetted, on the vetted port (`pinned_connector`),
  * counts what the server sends and cuts it off (byte_budget),
  * reads the server's login answer while it is still in the clear and refuses a routing redirect ("connect to this
    host and port instead"), which the driver would otherwise follow without asking the net guard.

Limit: with TLS the login answer is encrypted end to end and the relay cannot read it. A redirect is then noticed only
after the fact (the driver hangs up the relay's connection to follow it), and the connection is refused, but the driver
may already have dialled the other address. Keep the server's egress filtered if that matters.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import math
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import pyodbc

from qbase.shared.js import locale_key

from .byte_budget import MAX_RESPONSE_BYTES
from .connection_watch import ConnectionLostError, ConnectionWatch, watch_connection
from .postgres import RelayRefusedError, _Relay
from .readonly_guard import query_allowlist
from .types import STATEMENT_TIMEOUT_MS, CatalogSchema, DatabaseMetadata, encode_view_definition

# one connection per request, never shared between requests: the driver manager must not pool them
pyodbc.pooling = False

ODBC_DRIVER = "ODBC Driver 18 for SQL Server"
REDIRECT_MESSAGE = "The server asked to redirect the connection, which is not allowed."


def _schema_filter(alias: str) -> str:
    # @schemas is a JSON array of names (see `schemas_param`); empty means "all user schemas". A comma list would split a
    # schema whose name holds a comma. SQL Server does not promise to skip the OPENJSON side of the OR, and OPENJSON('')
    # is an error, so the empty value is turned into an empty array there.
    return f"(@schemas = '' OR {alias}.name IN (SELECT value FROM OPENJSON(IIF(@schemas = '', '[]', @schemas))))"


def schemas_param(schemas: list[str]) -> str:
    """The value bound to @schemas: '' for every schema, else a JSON array of names."""
    return "" if not schemas else json.dumps(schemas, separators=(",", ":"), ensure_ascii=False)


SQLSERVER_QUERIES: dict[str, str] = {
    "server": "SELECT DB_NAME() AS database_name, @@VERSION AS version",
    # 1 when the login can change data or the server: see connect_sql_server
    "privileges": "SELECT IS_SRVROLEMEMBER('sysadmin') AS is_sysadmin, IS_MEMBER('db_owner') AS is_db_owner",
    "tables": f"""
        SELECT s.name AS [schema], t.name AS [table], 'BASE TABLE' AS type,
               CAST(ep.value AS nvarchar(4000)) AS comment,
               (SELECT SUM(p.rows) FROM sys.partitions p
                 WHERE p.object_id = t.object_id AND p.index_id IN (0, 1)) AS [rows]
        FROM sys.tables t
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        LEFT JOIN sys.extended_properties ep
               ON ep.class = 1 AND ep.major_id = t.object_id AND ep.minor_id = 0 AND ep.name = 'MS_Description'
        WHERE t.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, t.name""",
    "views": f"""
        SELECT s.name AS [schema], v.name AS view_name,
               OBJECT_DEFINITION(v.object_id) AS view_definition
        FROM sys.views v
        JOIN sys.schemas s ON s.schema_id = v.schema_id
        WHERE v.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, v.name""",
    "columns": f"""
        SELECT s.name AS [schema], o.name AS [table], c.name AS name,
               CASE WHEN ty.is_user_defined = 1 AND ty.is_assembly_type = 0 AND bt.name IS NOT NULL
                    THEN bt.name ELSE ty.name END AS type,
               CASE WHEN ty.is_user_defined = 1 AND ty.is_assembly_type = 0 AND bt.name IS NOT NULL
                    THEN ty.name END AS domain,
               c.max_length AS max_length, c.precision AS [precision], c.scale AS scale,
               c.column_id AS ordinal_position, c.is_nullable AS nullable,
               dc.definition AS [default], CAST(ep.value AS nvarchar(4000)) AS comment,
               c.is_identity AS is_identity,
               CASE WHEN c.collation_name = CONVERT(sysname, DATABASEPROPERTYEX(DB_NAME(), 'Collation'))
                    THEN NULL ELSE c.collation_name END AS collation,
               cmp.definition AS generated_expression, cmp.is_persisted AS generated_stored
        FROM sys.columns c
        JOIN sys.objects o ON o.object_id = c.object_id AND o.type IN ('U', 'V')
        JOIN sys.schemas s ON s.schema_id = o.schema_id
        JOIN sys.types ty ON ty.user_type_id = c.user_type_id
        LEFT JOIN sys.types bt ON bt.user_type_id = ty.system_type_id AND ty.is_user_defined = 1
        LEFT JOIN sys.default_constraints dc ON dc.object_id = c.default_object_id
        LEFT JOIN sys.computed_columns cmp ON cmp.object_id = c.object_id AND cmp.column_id = c.column_id
        LEFT JOIN sys.extended_properties ep
               ON ep.class = 1 AND ep.major_id = c.object_id AND ep.minor_id = c.column_id AND ep.name = 'MS_Description'
        WHERE o.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, o.name, c.column_id""",
    "primaryKeys": f"""
        SELECT s.name AS [schema], t.name AS [table], c.name AS [column], ic.key_ordinal AS ord
        FROM sys.indexes i
        JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        JOIN sys.tables t ON t.object_id = i.object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE i.is_primary_key = 1 AND ic.is_included_column = 0
          AND t.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, t.name, ic.key_ordinal""",
    "foreignKeys": f"""
        SELECT s.name AS [schema], t.name AS [table], pc.name AS [column], fk.name AS foreign_key_name,
               rs.name AS reference_schema, rt.name AS reference_table, rc.name AS reference_column,
               fk.delete_referential_action_desc AS on_delete,
               fk.update_referential_action_desc AS on_update,
               fkc.constraint_column_id AS ord
        FROM sys.foreign_keys fk
        JOIN sys.foreign_key_columns fkc ON fkc.constraint_object_id = fk.object_id
        JOIN sys.tables t ON t.object_id = fk.parent_object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        JOIN sys.columns pc ON pc.object_id = fkc.parent_object_id AND pc.column_id = fkc.parent_column_id
        JOIN sys.tables rt ON rt.object_id = fk.referenced_object_id
        JOIN sys.schemas rs ON rs.schema_id = rt.schema_id
        JOIN sys.columns rc ON rc.object_id = fkc.referenced_object_id AND rc.column_id = fkc.referenced_column_id
        WHERE t.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, t.name, fk.name, fkc.constraint_column_id""",
    "indexes": f"""
        SELECT s.name AS [schema], t.name AS [table], i.name AS name, c.name AS [column],
               i.type_desc AS index_type, i.is_unique AS [unique], i.is_primary_key AS [primary],
               i.filter_definition AS [where],
               CASE WHEN ic.is_descending_key = 1 THEN 'DESC' ELSE 'ASC' END AS direction,
               CASE WHEN ic.key_ordinal > 0 THEN ic.key_ordinal ELSE ic.index_column_id END AS column_position
        FROM sys.indexes i
        JOIN sys.index_columns ic ON ic.object_id = i.object_id AND ic.index_id = i.index_id
        JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
        JOIN sys.tables t ON t.object_id = i.object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE i.type > 0 AND i.is_hypothetical = 0
          AND ((ic.is_included_column = 0 AND ic.key_ordinal > 0) OR i.type IN (3, 4, 5, 6))
          AND t.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, t.name, i.name,
                 CASE WHEN ic.key_ordinal > 0 THEN ic.key_ordinal ELSE ic.index_column_id END""",
    "checks": f"""
        SELECT s.name AS [schema], t.name AS [table], cc.definition AS expression
        FROM sys.check_constraints cc
        JOIN sys.tables t ON t.object_id = cc.parent_object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE t.is_ms_shipped = 0 AND {_schema_filter("s")}
        ORDER BY s.name, t.name, cc.name""",
    # alias types (CREATE TYPE ... FROM): the user-defined scalar types, with the system type each is made from
    "aliasTypes": f"""
        SELECT s.name AS [schema], ty.name AS name, bt.name AS base,
               ty.max_length AS max_length, ty.precision AS [precision], ty.scale AS scale
        FROM sys.types ty
        JOIN sys.schemas s ON s.schema_id = ty.schema_id
        JOIN sys.types bt ON bt.user_type_id = ty.system_type_id AND bt.is_user_defined = 0
        WHERE ty.is_user_defined = 1 AND ty.is_assembly_type = 0 AND ty.is_table_type = 0
          AND {_schema_filter("s")}
        ORDER BY s.name, ty.name""",
}

# --- pure conversion helpers (unit tested without a server) -----------------

_NCHAR_TYPES = {"nchar", "nvarchar"}
_CHAR_TYPES = {"char", "varchar", "binary", "varbinary"}
_EXACT_NUMERIC = {"decimal", "numeric"}
_FRACTIONAL = {"datetime2", "datetimeoffset", "time"}


def mssql_column_shape(type_: str, max_length: int, precision: int, scale: int) -> dict[str, Any]:
    """sys.columns stores bytes for n* types and -1 for MAX; translate to what QBase expects."""
    t = type_.lower()
    if t in _NCHAR_TYPES:
        return {
            "character_maximum_length": "max" if max_length == -1 else str(max_length // 2),
            "precision": None,
        }
    if t in _CHAR_TYPES:
        return {"character_maximum_length": "max" if max_length == -1 else str(max_length), "precision": None}
    if t in _EXACT_NUMERIC:
        return {"character_maximum_length": None, "precision": {"precision": precision, "scale": scale}}
    if t in _FRACTIONAL:
        return {"character_maximum_length": None, "precision": {"precision": scale, "scale": None}}
    return {"character_maximum_length": None, "precision": None}


def alias_base_type(base: str, max_length: int, precision: int, scale: int) -> str:
    """The text an alias type is made from: `varchar(11)`, `decimal(10,2)`, `int`."""
    t = base.lower()
    shape = mssql_column_shape(t, max_length, precision, scale)
    if shape["character_maximum_length"] is not None:
        return f"{t}({shape['character_maximum_length']})"
    if t in _EXACT_NUMERIC:
        return f"{t}({precision},{scale})"
    if t in _FRACTIONAL:
        return f"{t}({scale})"
    return t


def _action(desc: Any) -> str:
    return str("NO_ACTION" if desc is None else desc).replace("_", " ")


def build_fk_defs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """QBase shows fk_def as text; build the PostgreSQL-style definition including actions."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(f"{r['schema']}.{r['table']}.{r['foreign_key_name']}", []).append(r)
    out: list[dict[str, Any]] = []
    for group in groups.values():
        ordered = sorted(group, key=lambda r: r["ord"])
        first = ordered[0]
        definition = (
            f"FOREIGN KEY ({', '.join(r['column'] for r in ordered)}) "
            f"REFERENCES {first['reference_schema']}.{first['reference_table']} "
            f"({', '.join(r['reference_column'] for r in ordered)}) "
            f"ON DELETE {_action(first.get('on_delete'))} ON UPDATE {_action(first.get('on_update'))}"
        )
        out.extend(
            {
                "schema": r["schema"],
                "table": r["table"],
                "column": r["column"],
                "foreign_key_name": r["foreign_key_name"],
                "reference_schema": r["reference_schema"],
                "reference_table": r["reference_table"],
                "reference_column": r["reference_column"],
                "fk_def": definition,
            }
            for r in ordered
        )
    return out


def build_pk_defs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(f"{r['schema']}.{r['table']}", []).append(r)
    out: list[dict[str, Any]] = []
    for group in groups.values():
        ordered = sorted(group, key=lambda r: r["ord"])
        definition = f"PRIMARY KEY ({', '.join(r['column'] for r in ordered)})"
        out.extend(
            {"schema": r["schema"], "table": r["table"], "column": r["column"], "pk_def": definition} for r in ordered
        )
    return out


def _is_one(value: Any) -> bool:
    try:
        return value is not None and int(value) == 1
    except TypeError, ValueError:
        return False


def is_privileged_row(row: Mapping[str, Any] | None) -> bool:
    """The login holds a role that can change data or the server (1, not 0 or null)."""
    return row is not None and (_is_one(row.get("is_sysadmin")) or _is_one(row.get("is_db_owner")))


class PrivilegedLoginError(Exception):
    """The SQL Server login is a sysadmin or a db_owner, and INTROSPECT_ALLOW_PRIVILEGED is not 1."""

    def __init__(self) -> None:
        super().__init__("The SQL Server login is a sysadmin or a db_owner")


# --- the connection -----------------------------------------------------------------


@dataclass
class _Dialed:
    reader: asyncio.StreamReader
    writer: asyncio.StreamWriter

    def close(self) -> None:
        self.writer.close()


def pinned_connector(target: Mapping[str, Any], port: int) -> Callable[[Mapping[str, Any], Any, Any], Any]:
    """A connector that dials the address the net guard already vetted, and nothing else. A request for any other host or
    port (what a routing redirect asks for) fails instead, without dialling. `signal` has `.aborted` and `.reason`."""

    async def connect(options: Mapping[str, Any], _lookup: Any, signal: Any) -> _Dialed:
        if options["host"] != target["address"] or int(options["port"]) != port:
            raise ConnectionError(REDIRECT_MESSAGE)
        if signal.aborted:
            raise signal.reason
        reader, writer = await asyncio.open_connection(target["address"], port)
        return _Dialed(reader, writer)

    return connect


class _Signal:
    aborted = False
    reason: Exception | None = None


class _LoginWatch:
    """Reads the server's side of the TDS stream while the login is in the clear and raises RelayRefusedError when the login
    answer carries a routing ENVCHANGE. Message 1 is the pre-login answer; the next TDS message of type 4 is the login
    answer. Anything else (TLS handshake wrapped in TDS, TLS records) means the login is encrypted: nothing to read."""

    _TABULAR = 4
    _LENGTH_TOKENS = frozenset({0xAA, 0xAB, 0xAD, 0xE3, 0xED})  # ERROR, INFO, LOGINACK, ENVCHANGE, SSPI: 2-byte length
    _ENV_ROUTING = 20

    def __init__(self) -> None:
        self._buf = b""
        self._message = bytearray()
        self._messages = 0
        self.done = False

    def __call__(self, chunk: bytes) -> None:
        if self.done:
            return
        self._buf += chunk
        while len(self._buf) >= 8 and not self.done:
            kind, status, length = self._buf[0], self._buf[1], int.from_bytes(self._buf[2:4], "big")
            if kind != self._TABULAR or length < 8:
                self.done = True  # encrypted, or not TDS: the relay still counts and forwards the bytes
                return
            if len(self._buf) < length:
                return
            self._message += self._buf[8:length]
            self._buf = self._buf[length:]
            if len(self._message) > 1024 * 1024:
                self.done = True
                return
            if status & 1:  # end of message
                message, self._message = bytes(self._message), bytearray()
                self._messages += 1
                if self._messages > 1:
                    self.done = True
                    self._scan(message)

    def _scan(self, message: bytes) -> None:
        i = 0
        while i + 3 <= len(message):
            token = message[i]
            if token not in self._LENGTH_TOKENS:
                return  # DONE, FEATUREEXTACK and the rest come after what matters
            size = int.from_bytes(message[i + 1 : i + 3], "little")
            body = message[i + 3 : i + 3 + size]
            if token == 0xE3 and body[:1] == bytes([self._ENV_ROUTING]):
                raise RelayRefusedError(REDIRECT_MESSAGE)
            i += 3 + size


def _quote(value: str) -> str:
    """An ODBC connection string value: braces keep `;` and `=` inside it from being read as syntax."""
    return "{" + value.replace("}", "}}") + "}"


class _Request:
    def __init__(self, pool: OdbcPool) -> None:
        self._pool = pool
        self._inputs: dict[str, Any] = {}

    def input(self, name: str, *rest: Any) -> None:
        """input(name, value) or, as the Node driver had it, input(name, type, value)."""
        self._inputs[name] = rest[-1]

    async def query(self, text: str) -> dict[str, Any]:
        # the registered text names its parameter @name; ODBC binds by position, once per mention
        args: list[Any] = []
        for name, value in self._inputs.items():
            args.extend([value] * text.count(f"@{name}"))
            text = text.replace(f"@{name}", "?")
        return {"recordset": await self._pool.run(text, args)}


class OdbcPool:
    """What the introspector talks to: `request()` -> object with `input(...)` and `async query(text)` answering
    {"recordset": [row dicts]}, `async close()`, `on_error(callback)`. Wraps one pyodbc connection (autocommit) used from a
    worker thread, one statement at a time, and the byte-counting relay."""

    def __init__(self, conn: pyodbc.Connection, relay: _Relay) -> None:
        self._conn = conn
        self._relay = relay
        self._lock = asyncio.Lock()
        self._cursor: pyodbc.Cursor | None = None
        self._cursor_lock = threading.Lock()
        self._listeners: list[Callable[[Exception], None]] = []

    def on_error(self, callback: Callable[[Exception], None]) -> None:
        self._listeners.append(callback)

    def _fail(self, err: Exception) -> None:
        for fn in self._listeners:
            fn(err)

    def request(self) -> _Request:
        return _Request(self)

    def _execute(self, text: str, args: list[Any]) -> list[dict[str, Any]]:
        cursor = self._conn.cursor()
        with self._cursor_lock:
            self._cursor = cursor
        try:
            cursor.execute(text, *args)
            if cursor.description is None:
                return []
            names = [d[0] for d in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]
        finally:
            with self._cursor_lock:
                self._cursor = None
            with contextlib.suppress(pyodbc.Error):
                cursor.close()

    def _cancel(self) -> None:
        with self._cursor_lock:
            cursor = self._cursor
        if cursor is not None:
            with contextlib.suppress(pyodbc.Error):
                cursor.cancel()

    async def run(self, text: str, args: list[Any]) -> list[dict[str, Any]]:
        async with self._lock:
            if self._relay.finished.is_set():
                err = self._relay.error or ConnectionError("Connection terminated unexpectedly")
                self._fail(err)
                raise ConnectionLostError
            try:
                async with asyncio.timeout(STATEMENT_TIMEOUT_MS / 1000 + 5):
                    return await asyncio.to_thread(self._execute, text, args)
            except TimeoutError:
                await asyncio.to_thread(self._cancel)
                err = ConnectionError("The statement timed out")
                self._fail(err)
                raise err from None
            except pyodbc.Error as err:
                if self._relay.error is not None:
                    self._fail(self._relay.error)
                    raise self._relay.error from err
                if str(err.args[0] if err.args else "").startswith("08") or self._relay.finished.is_set():
                    self._fail(err)
                raise

    async def close(self) -> None:
        await asyncio.to_thread(self._cancel)
        with contextlib.suppress(Exception):
            await asyncio.to_thread(self._conn.close)
        await self._relay.close()


class SqlServerIntrospector:
    def __init__(self, pool: Any, watch: ConnectionWatch | None = None) -> None:
        self._pool = pool
        self._watch = watch
        # the text of every statement run: the tests check that each one is read-only
        self.sent_statements: list[str] = []

    async def _query(self, text: str, schemas: list[str]) -> list[dict[str, Any]]:
        if self._watch is not None:
            self._watch.assert_alive()
        _assert_registered(text)
        request = self._pool.request()
        if "@schemas" in text:
            request.input("schemas", schemas_param(schemas))
        self.sent_statements.append(text)
        result = await request.query(text)
        return list(result["recordset"])

    async def is_privileged_login(self) -> bool:
        """True when the login is a sysadmin or owns the database."""
        rows = await self._query(SQLSERVER_QUERIES["privileges"], [])
        return is_privileged_row(rows[0] if rows else None)

    async def catalog(self) -> list[CatalogSchema]:
        tables = await self._query(SQLSERVER_QUERIES["tables"], [])
        views = await self._query(SQLSERVER_QUERIES["views"], [])
        by_schema: dict[str, CatalogSchema] = {}

        def entry(schema: str) -> CatalogSchema:
            return by_schema.setdefault(schema, {"schema": schema, "tables": [], "views": []})

        for t in tables:
            entry(str(t["schema"]))["tables"].append(str(t["table"]))
        for v in views:
            entry(str(v["schema"]))["views"].append(str(v["view_name"]))
        return sorted(by_schema.values(), key=lambda e: locale_key(e["schema"]))

    async def introspect(self, schemas: list[str]) -> DatabaseMetadata:
        q = SQLSERVER_QUERIES
        server = (await self._query(q["server"], []))[0]
        tables = await self._query(q["tables"], schemas)
        views = await self._query(q["views"], schemas)
        columns = await self._query(q["columns"], schemas)
        pks = await self._query(q["primaryKeys"], schemas)
        fks = await self._query(q["foreignKeys"], schemas)
        indexes = await self._query(q["indexes"], schemas)
        checks = await self._query(q["checks"], schemas)
        alias_types = await self._query(q["aliasTypes"], schemas)

        def table_entry(t: dict[str, Any]) -> dict[str, Any]:
            entry: dict[str, Any] = {"schema": str(t["schema"]), "table": str(t["table"])}
            if t.get("rows") is not None:
                entry["rows"] = int(t["rows"])
            entry["type"] = str(t["type"])
            if t.get("comment"):
                entry["comment"] = str(t["comment"])
            return entry

        def view_entry(v: dict[str, Any]) -> dict[str, Any]:
            entry: dict[str, Any] = {"schema": str(v["schema"]), "view_name": str(v["view_name"])}
            if v.get("view_definition"):
                entry["view_definition"] = encode_view_definition(str(v["view_definition"]), "utf16le")
            return entry

        def column_entry(c: dict[str, Any]) -> dict[str, Any]:
            shape = mssql_column_shape(str(c["type"]), int(c["max_length"]), int(c["precision"]), int(c["scale"]))
            return {
                "schema": str(c["schema"]),
                "table": str(c["table"]),
                "name": str(c["name"]),
                "type": str(c["type"]),
                "ordinal_position": int(c["ordinal_position"]),
                "nullable": bool(c["nullable"]),
                "character_maximum_length": shape["character_maximum_length"],
                "precision": shape["precision"],
                "default": None if c.get("default") is None else str(c["default"]),
                "collation": str(c["collation"]) if c.get("collation") else None,
                "comment": str(c["comment"]) if c.get("comment") else None,
                "is_identity": bool(c.get("is_identity")),
                "is_array": False,
                # an alias type (sys.types, is_user_defined): `type` is its base type and `domain` its name, as for a
                # PostgreSQL domain
                "domain": str(c["domain"]) if c.get("domain") else None,
                "generated": {
                    "expression": str(c["generated_expression"]),
                    "stored": bool(c.get("generated_stored")),
                }
                if c.get("generated_expression")
                else None,
            }

        return {
            "database_name": str(server["database_name"]),
            "version": str(server["version"]).split("\n")[0].strip(),
            # like QBase's own scripts, views are listed as tables too (type VIEW); the views list only carries their
            # definitions
            "tables": [
                *(table_entry(t) for t in tables),
                *({"schema": str(v["schema"]), "table": str(v["view_name"]), "type": "VIEW"} for v in views),
            ],
            "views": [view_entry(v) for v in views],
            "columns": [column_entry(c) for c in columns],
            "pk_info": build_pk_defs(
                [
                    {
                        "schema": str(p["schema"]),
                        "table": str(p["table"]),
                        "column": str(p["column"]),
                        "ord": int(p["ord"]),
                    }
                    for p in pks
                ]
            ),
            "fk_info": build_fk_defs(
                [
                    {
                        "schema": str(f["schema"]),
                        "table": str(f["table"]),
                        "column": str(f["column"]),
                        "foreign_key_name": str(f["foreign_key_name"]),
                        "reference_schema": str(f["reference_schema"]),
                        "reference_table": str(f["reference_table"]),
                        "reference_column": str(f["reference_column"]),
                        "on_delete": str(f["on_delete"]),
                        "on_update": str(f["on_update"]),
                        "ord": int(f["ord"]),
                    }
                    for f in fks
                ]
            ),
            "indexes": [
                {
                    "schema": str(i["schema"]),
                    "table": str(i["table"]),
                    "name": str(i["name"]),
                    "column": str(i["column"]),
                    "index_type": str(i["index_type"]),
                    "unique": bool(i["unique"]),
                    "primary": bool(i["primary"]),
                    "direction": str(i["direction"]),
                    "column_position": int(i["column_position"]),
                    "where": str(i["where"]) if i.get("where") else None,
                }
                for i in indexes
            ],
            "check_constraints": [
                {"schema": str(c["schema"]), "table": str(c["table"]), "expression": str(c["expression"])}
                for c in checks
            ],
            # SQL Server has no enum or composite types; its alias types are listed here, and also travel as `domain` on
            # the columns that use them
            "custom_types": [
                {
                    "schema": str(a["schema"]),
                    "type": str(a["name"]),
                    "kind": "alias",
                    "base_type": alias_base_type(
                        str(a["base"]), int(a["max_length"]), int(a["precision"]), int(a["scale"])
                    ),
                }
                for a in alias_types
            ],
        }

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._pool.close()


_assert_registered = query_allowlist(SQLSERVER_QUERIES)


async def connect_sql_server(
    params: Mapping[str, Any],
    target: Mapping[str, Any],
    allow_privileged: bool = False,  # INTROSPECT_ALLOW_PRIVILEGED: accept a login that can change data
    max_response_bytes: int = MAX_RESPONSE_BYTES,
) -> SqlServerIntrospector:
    host, port = str(params["host"]), int(params["port"])
    ssl = bool(params["ssl"])
    trust = bool(params.get("trust_server_certificate", params.get("trustServerCertificate", False)))

    # connect to the address we already vetted, not the hostname again: the driver is pointed at the relay, which dials the
    # vetted address on the vetted port and nothing else
    dial = pinned_connector(target, port)

    async def open_upstream() -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        dialed = await dial({"host": target["address"], "port": port}, None, _Signal())
        return dialed.reader, dialed.writer

    relay = _Relay(str(target["address"]), port, max_response_bytes, dial=open_upstream, inspect=_LoginWatch())
    await relay.start()
    parts = [
        f"Driver={{{ODBC_DRIVER}}}",
        f"Server=tcp:127.0.0.1,{relay.local_port}",
        f"Database={_quote(str(params['database']))}",
        f"UID={_quote(str(params['user']))}",
        f"PWD={_quote(str(params['password']))}",
        f"Encrypt={'yes' if ssl else 'no'}",
        f"TrustServerCertificate={'yes' if trust else 'no'}",
        # the certificate is checked against the name the user typed, not the relay's address
        *([f"HostnameInCertificate={_quote(host)}"] if ssl else []),
        "ApplicationIntent=ReadOnly",
        "APP=qbase-introspect",
        "ConnectRetryCount=0",
    ]
    try:
        conn = await asyncio.to_thread(lambda: pyodbc.connect(";".join(parts), autocommit=True, timeout=10))
    except pyodbc.Error as err:
        await relay.close()
        if relay.error is not None:
            raise relay.error from err
        raise
    except BaseException:
        await relay.close()
        raise
    conn.timeout = math.ceil(STATEMENT_TIMEOUT_MS / 1000)

    pool = OdbcPool(conn, relay)
    # a driver that followed a redirect has hung up the relay's connection: with TLS that is the only sign of it
    with contextlib.suppress(TimeoutError):
        await asyncio.wait_for(relay.finished.wait(), 0.05)
    if relay.finished.is_set():
        await pool.close()
        raise relay.error or ConnectionError(REDIRECT_MESSAGE)
    watch = watch_connection(pool, str(params["password"]))
    introspector = SqlServerIntrospector(pool, watch)
    # ApplicationIntent only routes the connection; the login is what limits it. A login that can change data is refused
    # unless the operator accepts it.
    if not allow_privileged:
        try:
            privileged = await introspector.is_privileged_login()
        except BaseException:
            await pool.close()
            raise
        if privileged:
            await pool.close()
            raise PrivilegedLoginError
    return introspector


__all__ = [
    "SQLSERVER_QUERIES",
    "OdbcPool",
    "PrivilegedLoginError",
    "SqlServerIntrospector",
    "alias_base_type",
    "build_fk_defs",
    "build_pk_defs",
    "connect_sql_server",
    "is_privileged_row",
    "mssql_column_shape",
    "pinned_connector",
    "schemas_param",
]
