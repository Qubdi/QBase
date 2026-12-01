"""The database client (port of node-reference:server/src/db/client.ts): one SQLAlchemy async engine over psycopg 3.

`create_db(url)` is cheap and does not connect: the pool opens connections when the first query runs. The query
helpers take SQL with named `:binds` and return plain dicts; a failed statement raises `QueryError`, whose message
carries the statement and the values (so nothing may log it as it is: see lib/safe_error.py)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from psycopg.errors import QueryCanceled
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine


class QueryError(Exception):
    """A statement the database refused. The driver's error is `cause` (and `__cause__`)."""

    def __init__(self, query: str, params: Any, cause: BaseException | None = None) -> None:
        super().__init__(f"Failed query: {query}\nparams: {params}")
        self.query = query
        self.params = params
        self.cause = cause
        self.__cause__ = cause


def sqlalchemy_url(url: str) -> str:
    """postgres://, postgresql:// and postgres+anything:// all become the psycopg 3 dialect."""
    parts = urlsplit(url)
    scheme = parts.scheme.split("+", 1)[0]
    if scheme not in ("postgres", "postgresql"):
        raise ValueError(f"DATABASE_URL must be a PostgreSQL URL (got scheme {parts.scheme!r})")
    return urlunsplit(parts._replace(scheme="postgresql+psycopg"))


class Tx:
    """The statements of one transaction (what `Db.transaction()` hands out): the same helpers as `Db`, on one
    connection, committed together when the block ends and rolled back when it raises."""

    def __init__(self, db: Db, conn: AsyncConnection) -> None:
        self._db = db
        self.conn = conn

    async def execute(self, query: str, params: Mapping[str, Any] | None = None) -> int:
        result = await self._db._run(self.conn, query, params)
        return int(result.rowcount)

    async def fetch(self, query: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        result = await self._db._run(self.conn, query, params)
        return [dict(row) for row in result.mappings().all()]

    async def fetchrow(self, query: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        rows = await self.fetch(query, params)
        return rows[0] if rows else None

    async def fetchval(self, query: str, params: Mapping[str, Any] | None = None) -> Any:
        row = await self.fetchrow(query, params)
        return next(iter(row.values())) if row else None


class Db:
    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Tx]:
        """Several statements that succeed or fail together."""
        async with self.engine.begin() as conn:
            yield Tx(self, conn)

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[AsyncConnection]:
        """A connection in a transaction that commits when the block ends and rolls back when it raises."""
        async with self.engine.begin() as conn:
            yield conn

    async def _run(self, conn: AsyncConnection, query: str, params: Mapping[str, Any] | None) -> Any:
        try:
            return await conn.execute(text(query), dict(params or {}))
        except DBAPIError as err:
            # a statement the server cancelled for running too long says only that: no statement and no values
            for found in (err.orig, getattr(err.orig, "__cause__", None)):
                if isinstance(found, QueryCanceled):
                    raise found from None
            raise QueryError(query, dict(params or {}), err.orig) from err.orig

    async def execute(self, query: str, params: Mapping[str, Any] | None = None) -> int:
        """Runs one statement in its own transaction; returns the number of rows it changed."""
        async with self.connection() as conn:
            result = await self._run(conn, query, params)
            return int(result.rowcount)

    async def fetch(self, query: str, params: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
        async with self.connection() as conn:
            result = await self._run(conn, query, params)
            return [dict(row) for row in result.mappings().all()]

    async def fetchrow(self, query: str, params: Mapping[str, Any] | None = None) -> dict[str, Any] | None:
        rows = await self.fetch(query, params)
        return rows[0] if rows else None

    async def fetchval(self, query: str, params: Mapping[str, Any] | None = None) -> Any:
        row = await self.fetchrow(query, params)
        return next(iter(row.values())) if row else None

    select = fetch

    async def close(self) -> None:
        await self.engine.dispose()


def create_db(
    url: str,
    *,
    pool_max: int = 10,
    statement_timeout_seconds: int = 0,
    statement_timeout_ms: int | None = None,
    lock_timeout_ms: int = 0,
    application_name: str = "qbase",
) -> Db:
    options: list[str] = []
    timeout_ms = statement_timeout_ms if statement_timeout_ms is not None else statement_timeout_seconds * 1000
    if timeout_ms > 0:
        options.append(f"-c statement_timeout={timeout_ms}")
    if lock_timeout_ms > 0:
        options.append(f"-c lock_timeout={lock_timeout_ms}")
    connect_args: dict[str, Any] = {"application_name": application_name}
    if options:
        connect_args["options"] = " ".join(options)
    engine = create_async_engine(
        sqlalchemy_url(url),
        pool_size=pool_max,
        max_overflow=0,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    return Db(engine)


def row_values(rows: Sequence[Mapping[str, Any]], key: str) -> list[Any]:
    return [r[key] for r in rows]


async def with_advisory_lock(
    db: Db, key: int, fn: Callable[[], Awaitable[Any]], *, wait: bool = True
) -> dict[str, Any]:
    """Runs `fn` while this process holds the Postgres advisory lock `key`, on a connection of its own (a crashed process
    drops it with its connection). With wait=False and the lock taken elsewhere, `fn` does not run. The lock is given back
    after the work, even when `fn` raises."""
    conn = await db.engine.connect()
    try:
        if wait:
            await conn.execute(text("select pg_advisory_lock(:k)"), {"k": key})
            held = True
        else:
            held = (await conn.execute(text("select pg_try_advisory_lock(:k)"), {"k": key})).scalar() is True
    except BaseException:
        await conn.invalidate()
        await conn.close()
        raise
    if not held:
        await conn.close()
        return {"ran": False}
    try:
        return {"ran": True, "value": await fn()}
    finally:
        try:
            await conn.execute(text("select pg_advisory_unlock(:k)"), {"k": key})
            await conn.close()
        except Exception:
            # a connection that may still hold the lock must not go back to the pool
            await conn.invalidate()
            await conn.close()
