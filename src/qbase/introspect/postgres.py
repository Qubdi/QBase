"""Port of node-reference:server/src/introspect/postgres.ts: reads a PostgreSQL catalog into the metadata the importer expects.

Every query is one of the fixed texts below (checked by the allowlist and the denylist before it leaves), runs inside a
READ ONLY transaction with a statement timeout, and is rolled back. The wire bytes go through a one-shot local relay that
counts them (byte_budget), because libpq opens its own socket.
"""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal

import psycopg
from psycopg.rows import dict_row

from qbase.shared.js import locale_key

from .byte_budget import MAX_RESPONSE_BYTES, ResponseTooLargeError, limit_received_bytes
from .connection_watch import ConnectionLostError, ConnectionWatch, watch_connection
from .readonly_guard import query_allowlist
from .types import STATEMENT_TIMEOUT_MS, CatalogSchema, DatabaseMetadata, encode_view_definition
from .typmod import decode_typmod, split_array_type


# $1 is always the schema filter (text[]); an empty array means "all user schemas".
def _user_schema(alias: str) -> str:
    return rf"""
    {alias}.nspname NOT IN ('pg_catalog', 'information_schema')
    AND {alias}.nspname NOT LIKE 'pg\_toast%'
    AND {alias}.nspname NOT LIKE 'pg\_temp%'
    AND (cardinality($1::text[]) = 0 OR {alias}.nspname = ANY($1::text[]))"""


_N = _user_schema("n")

POSTGRES_QUERIES: dict[str, str] = {
    "server": "SELECT current_database() AS database_name, version() AS version",
    "tables": f"""
        SELECT n.nspname AS schema, c.relname AS "table",
               GREATEST(c.reltuples, 0)::bigint AS rows,
               'BASE TABLE' AS type,
               obj_description(c.oid, 'pg_class') AS comment
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('r', 'p', 'f') AND NOT c.relispartition AND {_N}
        ORDER BY n.nspname, c.relname""",
    "views": f"""
        SELECT n.nspname AS schema, c.relname AS view_name,
               format('%I.%I', n.nspname, c.relname) AS qualified_name,
               c.relkind = 'm' AS materialized,
               pg_get_viewdef(c.oid, true) AS view_definition
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE c.relkind IN ('v', 'm') AND {_N}
        ORDER BY n.nspname, c.relname""",
    "columns": f"""
        SELECT n.nspname AS schema, c.relname AS "table", a.attname AS name,
               pg_catalog.format_type(
                   CASE WHEN t.typtype = 'd' THEN t.typbasetype ELSE a.atttypid END, NULL) AS type,
               CASE WHEN t.typtype = 'd' AND a.atttypmod = -1
                    THEN t.typtypmod ELSE a.atttypmod END AS typmod,
               CASE WHEN t.typtype = 'd' THEN t.typname END AS domain,
               a.attnum AS ordinal_position,
               NOT a.attnotnull AS nullable,
               CASE WHEN a.attgenerated IN ('s', 'v') THEN NULL
                    ELSE pg_get_expr(d.adbin, d.adrelid) END AS "default",
               CASE WHEN a.attgenerated IN ('s', 'v')
                    THEN pg_get_expr(d.adbin, d.adrelid) END AS generated_expression,
               a.attgenerated = 's' AS generated_stored,
               col_description(c.oid, a.attnum) AS comment,
               (a.attidentity <> '' OR pg_get_expr(d.adbin, d.adrelid) LIKE 'nextval(%') AS is_identity,
               co.collname AS collation
        FROM pg_attribute a
        JOIN pg_class c ON c.oid = a.attrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_type t ON t.oid = a.atttypid
        LEFT JOIN pg_attrdef d ON d.adrelid = a.attrelid AND d.adnum = a.attnum
        LEFT JOIN pg_collation co ON co.oid = a.attcollation AND a.attcollation <> t.typcollation
        WHERE a.attnum > 0 AND NOT a.attisdropped
          AND c.relkind IN ('r', 'p', 'f', 'v', 'm') AND NOT c.relispartition AND {_N}
        ORDER BY n.nspname, c.relname, a.attnum""",
    "primaryKeys": f"""
        SELECT n.nspname AS schema, c.relname AS "table", a.attname AS "column",
               pg_get_constraintdef(con.oid) AS pk_def
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        CROSS JOIN LATERAL unnest(con.conkey) WITH ORDINALITY AS k(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
        WHERE con.contype = 'p' AND NOT c.relispartition AND {_N}
        ORDER BY n.nspname, c.relname, k.ord""",
    "foreignKeys": f"""
        SELECT n.nspname AS schema, c.relname AS "table", a.attname AS "column",
               con.conname AS foreign_key_name,
               fn.nspname AS reference_schema, fc.relname AS reference_table,
               fa.attname AS reference_column,
               pg_get_constraintdef(con.oid) AS fk_def
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_class fc ON fc.oid = con.confrelid
        JOIN pg_namespace fn ON fn.oid = fc.relnamespace
        CROSS JOIN LATERAL unnest(con.conkey, con.confkey) WITH ORDINALITY AS k(attnum, fattnum, ord)
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum = k.attnum
        JOIN pg_attribute fa ON fa.attrelid = fc.oid AND fa.attnum = k.fattnum
        WHERE con.contype = 'f' AND NOT c.relispartition AND con.conparentid = 0
          AND {_N}
        ORDER BY n.nspname, c.relname, con.conname, k.ord""",
    "indexes": f"""
        SELECT n.nspname AS schema, t.relname AS "table", i.relname AS name,
               COALESCE(a.attname, pg_get_indexdef(ix.indexrelid, k.pos::int, true)) AS "column",
               am.amname AS index_type, ix.indisunique AS "unique", ix.indisprimary AS "primary",
               pg_get_expr(ix.indpred, ix.indrelid) AS "where",
               CASE WHEN (ix.indoption[k.pos - 1] & 1) = 1 THEN 'DESC' ELSE 'ASC' END AS direction,
               k.pos AS column_position
        FROM pg_index ix
        JOIN pg_class i ON i.oid = ix.indexrelid
        JOIN pg_class t ON t.oid = ix.indrelid
        JOIN pg_namespace n ON n.oid = t.relnamespace
        JOIN pg_am am ON am.oid = i.relam
        CROSS JOIN LATERAL generate_series(1, ix.indnkeyatts) AS k(pos)
        LEFT JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = ix.indkey[k.pos - 1]
        WHERE t.relkind IN ('r', 'p', 'm') AND NOT t.relispartition AND ix.indisvalid
          AND {_N}
        ORDER BY n.nspname, t.relname, i.relname, k.pos""",
    "checks": rf"""
        SELECT n.nspname AS schema, c.relname AS "table",
               regexp_replace(pg_get_constraintdef(con.oid),
                   '^CHECK \((.*)\)( NOT VALID)?$', '\1') AS expression
        FROM pg_constraint con
        JOIN pg_class c ON c.oid = con.conrelid
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE con.contype = 'c' AND NOT c.relispartition AND {_N}
        ORDER BY n.nspname, c.relname, con.conname""",
    "composites": f"""
        SELECT n.nspname AS schema, t.typname AS type,
               json_agg(json_build_object('field', a.attname,
                   'type', format_type(a.atttypid, a.atttypmod))
                   ORDER BY a.attnum) AS fields
        FROM pg_type t
        JOIN pg_class tc ON tc.oid = t.typrelid AND tc.relkind = 'c'
        JOIN pg_namespace n ON n.oid = t.typnamespace
        JOIN pg_attribute a ON a.attrelid = t.typrelid AND a.attnum > 0 AND NOT a.attisdropped
        WHERE t.typtype = 'c' AND {_N}
        GROUP BY n.nspname, t.typname
        ORDER BY n.nspname, t.typname""",
    "enums": f"""
        SELECT n.nspname AS schema, t.typname AS type,
               array_agg(e.enumlabel::text ORDER BY e.enumsortorder) AS values
        FROM pg_type t
        JOIN pg_enum e ON e.enumtypid = t.oid
        JOIN pg_namespace n ON n.oid = t.typnamespace
        WHERE {_N}
        GROUP BY n.nspname, t.typname
        ORDER BY n.nspname, t.typname""",
}

_assert_registered = query_allowlist(POSTGRES_QUERIES)

Row = dict[str, Any]


async def _send(conn: Any, sql: str) -> None:
    """A psycopg connection executes; the introspector's own client (and the tests' fakes) query."""
    execute = getattr(conn, "execute", None)
    if execute is not None:
        await execute(sql)
    else:
        await conn.query(sql)


async def with_read_only_transaction[T](conn: Any, work: Callable[[], Awaitable[T]]) -> T:
    """Runs `work` inside a READ ONLY transaction with a statement timeout, then always rolls back. PostgreSQL itself
    rejects any write attempted inside it."""
    await _send(conn, "BEGIN READ ONLY")
    try:
        await _send(conn, f"SET LOCAL statement_timeout = {int(STATEMENT_TIMEOUT_MS)}")
        return await work()
    finally:
        with contextlib.suppress(Exception):
            await _send(conn, "ROLLBACK")


class PgClient:
    """What the introspector talks to: `query(sql, *params)` answering {"rows": [...]}, `end()`, `on_error(callback)`.
    Wraps a psycopg async connection (autocommit, dict rows) and, when there is one, the byte-counting relay."""

    def __init__(self, conn: psycopg.AsyncConnection[Row], relay: _Relay | None = None) -> None:
        self._conn = conn
        self._relay = relay
        self._listeners: list[Callable[[Exception], None]] = []

    def on_error(self, callback: Callable[[Exception], None]) -> None:
        self._listeners.append(callback)

    def _fail(self, err: Exception) -> None:
        for fn in self._listeners:
            fn(err)

    async def query(self, sql: str, *params: Any) -> dict[str, Any]:
        if self._conn.closed or self._conn.broken:
            self._fail(psycopg.OperationalError("Connection terminated unexpectedly"))
            raise ConnectionLostError
        text, args = sql, None
        if params:
            # psycopg binds with %(name)s: literal percent signs are doubled, the one numbered parameter is renamed
            text, args = sql.replace("%", "%%").replace("$1", "%(p1)s"), {"p1": params[0]}
        try:
            async with asyncio.timeout(STATEMENT_TIMEOUT_MS / 1000 + 5):
                cur = await self._conn.execute(text, args)
                rows = await cur.fetchall() if cur.description else []
        except psycopg.OperationalError as err:
            if self._relay is not None and self._relay.error is not None:
                self._fail(self._relay.error)
                raise self._relay.error from err
            if self._conn.closed or self._conn.broken:
                self._fail(err)
            raise
        return {"rows": rows}

    async def end(self) -> None:
        with contextlib.suppress(Exception):
            await self._conn.close()
        if self._relay is not None:
            await self._relay.close()


def _num(v: Any) -> int | float | None:
    return None if v is None else (int(v) if isinstance(v, int | bool) else float(v))


def _view_ddl(v: Row) -> str:
    body = str(v["view_definition"]).strip()
    body = body[:-1] if body.endswith(";") else body
    kind = "MATERIALIZED " if v["materialized"] else ""
    return f"CREATE {kind}VIEW {v['qualified_name']} AS {body}"


class PostgresIntrospector:
    def __init__(self, client: Any, watch: ConnectionWatch | None = None) -> None:
        self._client = client
        self._watch = watch

    async def _query(self, sql: str, schemas: list[str]) -> list[Row]:
        if self._watch is not None:
            self._watch.assert_alive()
        _assert_registered(sql)
        has_filter = "$1" in sql
        res = await self._client.query(sql, schemas) if has_filter else await self._client.query(sql)
        return list(res["rows"])

    async def catalog(self) -> list[CatalogSchema]:
        async def work() -> list[CatalogSchema]:
            tables = await self._query(POSTGRES_QUERIES["tables"], [])
            views = await self._query(POSTGRES_QUERIES["views"], [])
            by_schema: dict[str, CatalogSchema] = {}

            def entry(schema: str) -> CatalogSchema:
                return by_schema.setdefault(schema, {"schema": schema, "tables": [], "views": []})

            for t in tables:
                entry(str(t["schema"]))["tables"].append(str(t["table"]))
            for v in views:
                entry(str(v["schema"]))["views"].append(str(v["view_name"]))
            return sorted(by_schema.values(), key=lambda e: locale_key(e["schema"]))

        return await with_read_only_transaction(self._client, work)

    async def introspect(self, schemas: list[str]) -> DatabaseMetadata:
        async def work() -> DatabaseMetadata:
            q = POSTGRES_QUERIES
            # sequential: one connection cannot run queries in parallel
            server = (await self._query(q["server"], []))[0]
            tables = await self._query(q["tables"], schemas)
            views = await self._query(q["views"], schemas)
            columns = await self._query(q["columns"], schemas)
            pks = await self._query(q["primaryKeys"], schemas)
            fks = await self._query(q["foreignKeys"], schemas)
            indexes = await self._query(q["indexes"], schemas)
            enums = await self._query(q["enums"], schemas)
            composites = await self._query(q["composites"], schemas)
            checks = await self._query(q["checks"], schemas)

            table_rows: list[dict[str, Any]] = []
            for t in tables:
                row: dict[str, Any] = {"schema": str(t["schema"]), "table": str(t["table"])}
                if t["rows"] is not None:
                    row["rows"] = _num(t["rows"])
                row["type"] = str(t["type"])
                if t["comment"]:
                    row["comment"] = str(t["comment"])
                table_rows.append(row)
            # like QBase's own scripts, views are listed as tables too (type VIEW); the views list only carries their
            # definitions
            table_rows += [{"schema": str(v["schema"]), "table": str(v["view_name"]), "type": "VIEW"} for v in views]

            view_rows: list[dict[str, Any]] = []
            for v in views:
                vrow: dict[str, Any] = {"schema": str(v["schema"]), "view_name": str(v["view_name"])}
                # pg_get_viewdef returns only the SELECT; QBase parses a full CREATE VIEW statement to find what a view
                # depends on
                if v["view_definition"]:
                    vrow["view_definition"] = encode_view_definition(_view_ddl(v), "utf8")
                view_rows.append(vrow)

            column_rows = []
            for c in columns:
                split = split_array_type(str(c["type"]))
                decoded = decode_typmod(split["base"], int(c["typmod"]))
                column_rows.append(
                    {
                        "schema": str(c["schema"]),
                        "table": str(c["table"]),
                        "name": str(c["name"]),
                        "type": split["base"],
                        "ordinal_position": int(c["ordinal_position"]),
                        "nullable": bool(c["nullable"]),
                        "character_maximum_length": decoded["character_maximum_length"],
                        "precision": decoded["precision"],
                        "default": None if c["default"] is None else str(c["default"]),
                        "collation": str(c["collation"]) if c["collation"] else None,
                        "comment": str(c["comment"]) if c["comment"] else None,
                        "is_identity": bool(c["is_identity"]),
                        "is_array": split["is_array"],
                        "domain": str(c["domain"]) if c["domain"] else None,
                        "generated": {
                            "expression": str(c["generated_expression"]),
                            "stored": bool(c["generated_stored"]),
                        }
                        if c["generated_expression"]
                        else None,
                    }
                )

            custom_types: list[dict[str, Any]] = [
                {
                    "schema": str(e["schema"]),
                    "type": str(e["type"]),
                    "kind": "enum",
                    "values": [str(x) for x in e["values"]] if isinstance(e["values"], list) else [],
                }
                for e in enums
            ] + [
                {
                    "schema": str(t["schema"]),
                    "type": str(t["type"]),
                    "kind": "composite",
                    "fields": [{"field": str(f["field"]), "type": str(f["type"])} for f in t["fields"]]
                    if isinstance(t["fields"], list)
                    else [],
                }
                for t in composites
            ]

            return {
                "database_name": str(server["database_name"]),
                "version": str(server["version"]),
                "tables": table_rows,
                "views": view_rows,
                "columns": column_rows,
                "pk_info": [{k: str(p[k]) for k in ("schema", "table", "column", "pk_def")} for p in pks],
                "fk_info": [
                    {
                        k: str(f[k])
                        for k in (
                            "schema",
                            "table",
                            "column",
                            "foreign_key_name",
                            "reference_schema",
                            "reference_table",
                            "reference_column",
                            "fk_def",
                        )
                    }
                    for f in fks
                ],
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
                        "where": str(i["where"]) if i["where"] else None,
                    }
                    for i in indexes
                ],
                "check_constraints": [
                    {"schema": str(c["schema"]), "table": str(c["table"]), "expression": str(c["expression"])}
                    for c in checks
                ],
                "custom_types": custom_types,
            }

        return await with_read_only_transaction(self._client, work)

    async def close(self) -> None:
        with contextlib.suppress(Exception):
            await self._client.end()


def postgres_ssl(*, ssl: bool, trust_server_certificate: bool, host: str) -> dict[str, Any] | Literal[False]:
    """TLS options for a connection. SNI must be a hostname, so an IP literal sends none."""
    if not ssl:
        return False
    try:
        ipaddress.ip_address(host.split("%")[0])
        is_ip = True
    except ValueError:
        is_ip = False
    return {**({} if is_ip else {"server_name": host}), "verify": not trust_server_certificate}


class RelayRefusedError(Exception):
    """What a relay's `inspect` hook raises to cut the connection off (the message is what the caller is told)."""


Dial = Callable[[], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]


class _Relay:
    """One-shot loopback relay between a driver and the vetted address. The driver opens its own socket, so this is where
    the bytes the server sends are counted and cut off; TLS (if any) runs end to end through it. `dial` opens the upstream
    connection (default: the vetted address and port), `inspect` sees every chunk the server sends before the driver does
    and may raise RelayRefusedError to close both sides."""

    def __init__(
        self,
        address: str,
        port: int,
        limit: int,
        *,
        dial: Dial | None = None,
        inspect: Callable[[bytes], None] | None = None,
    ) -> None:
        self._address = address
        self._port = port
        self._limit = limit
        self._dial = dial
        self._inspect = inspect
        self.finished = asyncio.Event()
        self.error: Exception | None = None
        self.local_port = 0
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task[None]] = set()
        self._writers: list[asyncio.StreamWriter] = []

    async def _open(self) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
        return await asyncio.open_connection(self._address, self._port)

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._on_client, "127.0.0.1", 0)
        self.local_port = self._server.sockets[0].getsockname()[1]

    async def _on_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        # one connection only: nothing else gets to use the relay
        if self._server is not None:
            self._server.close()
        self._writers.append(writer)
        try:
            async with asyncio.timeout(10):
                up_reader, up_writer = await (self._dial or self._open)()
        except (OSError, TimeoutError) as err:
            self.error = err if isinstance(err, OSError) else ConnectionError("connection timed out")
            writer.close()
            return
        self._writers.append(up_writer)
        limited = limit_received_bytes(up_reader, up_writer, self._limit)

        async def read_server(n: int) -> bytes:
            chunk = await limited.read(n)
            if self._inspect is not None and chunk:
                self._inspect(chunk)
            return chunk

        async def pump(read: Callable[[int], Awaitable[bytes]], out: asyncio.StreamWriter) -> None:
            try:
                while chunk := await read(65536):
                    out.write(chunk)
                    await out.drain()
            except (ResponseTooLargeError, RelayRefusedError) as err:
                self.error = err
            except OSError, asyncio.IncompleteReadError:
                pass
            finally:
                for w in (writer, up_writer):
                    w.close()
                self.finished.set()

        for coro in (pump(reader.read, up_writer), pump(read_server, writer)):
            task = asyncio.ensure_future(coro)
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
        for task in list(self._tasks):
            task.cancel()
        for w in self._writers:
            w.close()
        await asyncio.gather(*self._tasks, return_exceptions=True)


async def connect_postgres(
    params: Mapping[str, Any], target: Mapping[str, Any], max_response_bytes: int = MAX_RESPONSE_BYTES
) -> PostgresIntrospector:
    tls = postgres_ssl(
        ssl=bool(params["ssl"]), trust_server_certificate=bool(params["trust_server_certificate"]), host=params["host"]
    )
    # connect to the address we already vetted, not the hostname again: libpq is pointed at the relay (hostaddr) and keeps
    # the hostname only for the certificate check and SNI
    relay = _Relay(target["address"], int(params["port"]), max_response_bytes)
    await relay.start()
    extra: dict[str, Any] = {"sslmode": "disable"}
    if tls is not False:
        extra = {"sslmode": "verify-full" if tls["verify"] else "require"}
        if tls["verify"]:
            extra["sslrootcert"] = "system"
        if "server_name" not in tls:
            extra["sslsni"] = 0
    try:
        conn = await psycopg.AsyncConnection.connect(
            host=params["host"],
            hostaddr="127.0.0.1",
            port=relay.local_port,
            dbname=params["database"],
            user=params["user"],
            password=params["password"],
            connect_timeout=10,
            application_name="qbase-introspect",
            options=f"-c statement_timeout={STATEMENT_TIMEOUT_MS}",
            autocommit=True,
            row_factory=dict_row,
            **extra,
        )
    except psycopg.Error as err:
        await relay.close()
        if relay.error is not None:
            raise relay.error from err
        raise
    except BaseException:
        await relay.close()
        raise
    client = PgClient(conn, relay)
    watch = watch_connection(client, str(params["password"]))
    return PostgresIntrospector(client, watch)


__all__ = [
    "POSTGRES_QUERIES",
    "PgClient",
    "PostgresIntrospector",
    "RelayRefusedError",
    "connect_postgres",
    "postgres_ssl",
    "with_read_only_transaction",
]
