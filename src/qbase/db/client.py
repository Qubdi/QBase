"""The database client (port of node-reference:server/src/db/client.ts): a psycopg 3 connection pool.

`create_db(url)` is cheap and does not connect: the pool opens connections when the first query runs. The query
helpers take SQL with named `:binds` and return plain dicts; a failed statement raises `QueryError`, whose message
carries the statement and the values (so nothing may log it as it is: see lib/safe_error.py).

A lone statement runs on a pooled connection in autocommit mode (it is atomic by itself, so it needs no BEGIN and
COMMIT); several statements that must succeed or fail together use `transaction()`. The SQL is handed to the driver
directly: no query builder sits in between, which is what keeps a request that makes a couple of lookups cheap."""

from __future__ import annotations

import asyncio
import logging
import re
import select
import time
import weakref
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import psycopg
from psycopg import AsyncConnection, AsyncCursor
from psycopg.errors import QueryCanceled
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool
from psycopg_pool.base import AttemptWithBackoff

# like Node's pool: a request waits at most this long for a free connection, then fails, instead of queueing for good
CONNECTION_WAIT_SECONDS = 5.0
# the longest a connection may sit inside an open transaction doing nothing (Node's default: one minute; 0 turns it off)
IDLE_IN_TRANSACTION_TIMEOUT_MS = 60_000
# an idle connection is closed after this long (Node: idleTimeoutMillis 30 s)
IDLE_CLOSE_SECONDS = 30.0
# a pooled connection that has not been used for this long is tested before it is handed out again (a database restart or a
# firewall may have cut it); one used a moment ago is trusted, so the check costs nothing on a busy server
IDLE_CHECK_SECONDS = 10.0


# The pool retries a failed connection on a back-off (1 s, 2 s, 4 s ...). After a database outage a request would then wait for
# the next retry, up to a minute, although the database is back. Node's pool tries a fresh connection for each request; this
# makes the pool retry quickly and at a flat rate instead, and give a chain of retries up after RECONNECT_GIVE_UP_SECONDS (the
# next request that needs a connection starts a new one). These are the pool library's own settings, shared by its pools.
AttemptWithBackoff.INITIAL_DELAY = 0.2
AttemptWithBackoff.DELAY_BACKOFF = 1.0
RECONNECT_GIVE_UP_SECONDS = 10.0
# the pool logs each failed attempt as a warning; the application reports a database outage itself (health, request errors)
logging.getLogger("psycopg.pool").setLevel(logging.ERROR)


class QueryError(Exception):
    """A statement the database refused. The driver's error is `cause` (and `__cause__`)."""

    def __init__(self, query: str, params: Any, cause: BaseException | None = None) -> None:
        super().__init__(f"Failed query: {query}\nparams: {params}")
        self.query = query
        self.params = params
        self.cause = cause
        self.__cause__ = cause


def sqlalchemy_url(url: str) -> str:
    """postgres://, postgresql:// and postgres+anything:// all become the psycopg 3 dialect (the migrations use SQLAlchemy)."""
    parts = urlsplit(url)
    scheme = parts.scheme.split("+", 1)[0]
    if scheme not in ("postgres", "postgresql"):
        raise ValueError(f"DATABASE_URL must be a PostgreSQL URL (got scheme {parts.scheme!r})")
    return urlunsplit(parts._replace(scheme="postgresql+psycopg"))


def conninfo_of(url: str) -> str:
    """The libpq connection URL of a DATABASE_URL (postgres://, postgresql:// and postgres+anything:// are accepted)."""
    parts = urlsplit(url)
    scheme = parts.scheme.split("+", 1)[0]
    if scheme not in ("postgres", "postgresql"):
        raise ValueError(f"DATABASE_URL must be a PostgreSQL URL (got scheme {parts.scheme!r})")
    return urlunsplit(parts._replace(scheme="postgresql"))


# `:name` binds, as the SQL of this code base writes them (a `::` cast and a `\:` are not binds), become psycopg's `%(name)s`;
# a literal `%` is doubled. A statement is converted once.
_BIND = re.compile(r"(?<![:\w\\]):(\w+)(?!:)")
_converted: dict[str, bytes] = {}


def to_psycopg(query: str) -> bytes:
    """The statement as the driver takes it (bytes: the driver's own typing wants a literal string for text)."""
    sql = _converted.get(query)
    if sql is None:
        sql = _BIND.sub(r"%(\1)s", query.replace("%", "%%")).replace("\\:", ":").encode()
        if len(_converted) > 4000:
            _converted.clear()
        _converted[query] = sql
    return sql


def _socket_has_data(conn: AsyncConnection[DictRow]) -> bool:
    """Does an idle connection have anything to read? Nothing is expected, so data means the end of the stream (the peer closed
    it) or noise; either way the connection is not to be used. `poll` has no limit on the number of the descriptor, which
    `select` has (1,024) and a server with many open streams goes past."""
    if conn.closed:
        return True
    poller = select.poll()
    poller.register(conn.pgconn.socket, select.POLLIN)
    return bool(poller.poll(0))


class Tx:
    """The statements of one transaction (what `Db.transaction()` hands out): the same helpers as `Db`, on one
    connection, committed together when the block ends and rolled back when it raises."""

    def __init__(self, db: Db, conn: AsyncConnection[DictRow]) -> None:
        self._db = db
        self.conn = conn

    async def execute(self, query: str, params: Mapping[str, Any] | None = None) -> int:
        cursor = await self._db.run(self.conn, query, params)
        return int(cursor.rowcount)

    async def fetch(self, query: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        cursor = await self._db.run(self.conn, query, params)
        return [dict(row) for row in await cursor.fetchall()] if cursor.description else []

    async def fetchrow(self, query: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        rows = await self.fetch(query, params)
        return rows[0] if rows else None

    async def fetchval(self, query: str, params: Mapping[str, Any] | None = None) -> Any:
        row = await self.fetchrow(query, params)
        return next(iter(row.values())) if row else None


class Db:
    def __init__(self, pool: AsyncConnectionPool[AsyncConnection[DictRow]]) -> None:
        self.pool = pool
        self._opened = False
        self._open_lock: asyncio.Lock | None = None
        self._last_used: weakref.WeakKeyDictionary[Any, float] = weakref.WeakKeyDictionary()

    async def _ready(self) -> None:
        """Opens the pool on first use (it needs a running event loop, which `create_db` may not have)."""
        if self._opened:
            return
        if self._open_lock is None:
            self._open_lock = asyncio.Lock()
        async with self._open_lock:
            if not self._opened:
                await self.pool.open()
                self._opened = True

    async def _check(self, conn: AsyncConnection[DictRow]) -> None:
        """Hands a connection out only when it is known to be alive. The server (or a proxy, or a firewall) may have cut an
        idle connection: its socket is then readable (end of stream), which one system call shows, with no round trip to the
        database. A connection that sat idle for a while is also tested with a real round trip, because a cut that was never
        announced shows no end of stream."""
        if _socket_has_data(conn):
            await conn.close()
            raise psycopg.OperationalError("the connection was cut while idle")
        if time.monotonic() - self._last_used.get(conn, 0.0) >= IDLE_CHECK_SECONDS:
            await AsyncConnectionPool.check_connection(conn)

    async def _checkout(self) -> AsyncConnection[DictRow]:
        """A connection that is known to be alive. One found dead is closed and the next one taken at once (the pool's own
        check would wait between tries); when the pool has none, it opens a new one."""
        await self._ready()
        for _ in range(self.pool.max_size + 1):
            conn = await self.pool.getconn()
            try:
                await self._check(conn)
            except Exception:
                await self.discard(conn)
                continue
            except BaseException:  # a cancel mid-check: the connection must not stay checked out
                await self.discard(conn)
                raise
            return conn
        raise psycopg.OperationalError("no usable database connection")

    @asynccontextmanager
    async def _connection(self) -> AsyncIterator[AsyncConnection[DictRow]]:
        conn = await self._checkout()
        try:
            yield conn
        finally:
            await self.release(conn)

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Tx]:
        """Several statements that succeed or fail together."""
        async with self._connection() as conn, conn.transaction():
            yield Tx(self, conn)

    async def run(
        self, conn: AsyncConnection[DictRow], query: str, params: Mapping[str, Any] | None
    ) -> AsyncCursor[DictRow]:
        """One statement on `conn`. A statement the server cancelled for running too long says only that (no statement and
        no values); any other refusal is a `QueryError`."""
        try:
            return await conn.execute(to_psycopg(query), dict(params or {}))
        except QueryCanceled:
            raise
        except psycopg.Error as err:
            raise QueryError(query, dict(params or {}), err) from err

    async def execute(self, query: str, params: Mapping[str, Any] | None = None) -> int:
        """Runs one statement (atomic by itself); returns the number of rows it changed."""
        async with self._connection() as conn:
            cursor = await self.run(conn, query, params)
            return int(cursor.rowcount)

    async def fetch(self, query: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        async with self._connection() as conn:
            cursor = await self.run(conn, query, params)
            return [dict(row) for row in await cursor.fetchall()] if cursor.description else []

    async def fetchrow(self, query: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        rows = await self.fetch(query, params)
        return rows[0] if rows else None

    async def fetchval(self, query: str, params: Mapping[str, Any] | None = None) -> Any:
        row = await self.fetchrow(query, params)
        return next(iter(row.values())) if row else None

    select = fetch

    async def acquire(self) -> AsyncConnection[DictRow]:
        """A connection for the caller alone, until it is handed back with `release` (or `discard`): for a session-level
        advisory lock, which lives as long as the connection."""
        return await self._checkout()

    async def release(self, conn: AsyncConnection[DictRow]) -> None:
        self._last_used[conn] = time.monotonic()
        await self.pool.putconn(conn)

    async def discard(self, conn: AsyncConnection[DictRow]) -> None:
        """Closes a connection that may still hold something (a lock) instead of giving it back to the pool."""
        try:
            await conn.close()
        finally:
            await self.pool.putconn(conn)

    async def close(self) -> None:
        if self._opened:
            self._opened = False
            await self.pool.close()


def create_db(
    url: str,
    *,
    pool_max: int = 10,
    statement_timeout_seconds: int = 0,
    statement_timeout_ms: int | None = None,
    lock_timeout_ms: int = 0,
    idle_in_transaction_timeout_ms: int = IDLE_IN_TRANSACTION_TIMEOUT_MS,
    application_name: str = "qbase",
) -> Db:
    options: list[str] = []
    timeout_ms = statement_timeout_ms if statement_timeout_ms is not None else statement_timeout_seconds * 1000
    if timeout_ms > 0:
        options.append(f"-c statement_timeout={timeout_ms}")
    if lock_timeout_ms > 0:
        options.append(f"-c lock_timeout={lock_timeout_ms}")
    # a transaction left open (a crashed handler, a lost client) keeps its locks and its connection until the database ends it
    options.append(f"-c idle_in_transaction_session_timeout={max(idle_in_transaction_timeout_ms, 0)}")
    kwargs: dict[str, Any] = {"application_name": application_name, "autocommit": True, "row_factory": dict_row}
    if options:
        kwargs["options"] = " ".join(options)
    pool: AsyncConnectionPool[AsyncConnection[DictRow]] = AsyncConnectionPool(
        conninfo_of(url),
        min_size=1,
        max_size=pool_max,
        kwargs=kwargs,
        open=False,
        timeout=CONNECTION_WAIT_SECONDS,
        reconnect_timeout=RECONNECT_GIVE_UP_SECONDS,
        max_idle=IDLE_CLOSE_SECONDS,
        name="qbase",
    )
    return Db(pool)


def row_values(rows: Sequence[Mapping[str, Any]], key: str) -> list[Any]:
    return [r[key] for r in rows]


async def with_advisory_lock(
    db: Db, key: int, fn: Callable[[], Awaitable[Any]], *, wait: bool = True
) -> dict[str, Any]:
    """Runs `fn` while this process holds the Postgres advisory lock `key`, on a connection of its own (a crashed process
    drops it with its connection). With wait=False and the lock taken elsewhere, `fn` does not run. The lock is given back
    after the work, even when `fn` raises."""
    conn = await db.acquire()
    try:
        if wait:
            await db.run(conn, "select pg_advisory_lock(:k)", {"k": key})
            held = True
        else:
            cursor = await db.run(conn, "select pg_try_advisory_lock(:k) as ok", {"k": key})
            row = await cursor.fetchone()
            held = row is not None and row["ok"] is True
    except BaseException:
        await db.discard(conn)
        raise
    if not held:
        await db.release(conn)
        return {"ran": False}
    try:
        return {"ran": True, "value": await fn()}
    finally:
        try:
            await db.run(conn, "select pg_advisory_unlock(:k)", {"k": key})
            await db.release(conn)
        except Exception:
            # a connection that may still hold the lock must not go back to the pool
            await db.discard(conn)
        except BaseException:  # a cancel during the unlock: same, and the cancel goes on
            await db.discard(conn)
            raise
