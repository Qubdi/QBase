"""Port of node-reference:server/src/lib/counters.ts: counters inside a fixed window, for the rate limits and the lockouts.

A window opens at the first hit on a key and closes `window_ms` later; the count starts again after that. The store is
an object with async `hit(key, window_ms)` -> {"count", "resetInMs"}, `peek(key)` -> the same or None, `clear(key)`."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol

from qbase_server.db.client import Db


class Hit(dict[str, int]):
    """What a counter answers: `{"count", "resetInMs"}`, also readable as `.count` and `.reset_in_ms`."""

    @property
    def count(self) -> int:
        return self["count"]

    @property
    def reset_in_ms(self) -> int:
        return self["resetInMs"]


Window = Hit


class CounterStore(Protocol):
    async def hit(self, key: str, window_ms: float) -> Window: ...
    async def peek(self, key: str) -> Window | None: ...
    async def clear(self, key: str) -> None: ...


def _clock_ms() -> float:
    # read at call time, so a test that patches time.time moves it
    return time.time() * 1000


class MemoryCounters:
    """Counts in this process's memory; also what the shared store falls back to."""

    def __init__(self, max_keys: int = 10_000, now: Callable[[], float] | None = None) -> None:
        self.max_keys = max_keys
        self.now = now or _clock_ms
        # a dict keeps insertion order, so the oldest windows are at the front
        self.windows: dict[str, list[float]] = {}

    def _live(self, key: str, at: float) -> list[float] | None:
        w = self.windows.get(key)
        if w is not None and w[1] <= at:
            del self.windows[key]
            return None
        return w

    async def hit(self, key: str, window_ms: float) -> Window:
        at = self.now()
        w = self._live(key, at)
        if w is not None:
            w[0] += 1
            return Hit(count=int(w[0]), resetInMs=int(w[1] - at))
        # closed windows go first, then the oldest, so memory stays bounded
        for k in list(self.windows):
            if self.windows[k][1] > at:
                break
            del self.windows[k]
        if len(self.windows) >= self.max_keys:
            del self.windows[next(iter(self.windows))]
        self.windows[key] = [1, at + window_ms]
        return Hit(count=1, resetInMs=int(window_ms))

    async def peek(self, key: str) -> Window | None:
        at = self.now()
        w = self._live(key, at)
        return None if w is None else Hit(count=int(w[0]), resetInMs=int(w[1] - at))

    async def clear(self, key: str) -> None:
        self.windows.pop(key, None)


def create_memory_counters(max_keys: int = 10_000, now: Callable[[], float] | None = None) -> MemoryCounters:
    return MemoryCounters(max_keys, now)


class DbCounters:
    """Counts in Postgres, so every server process draws on the same numbers (the database's clock)."""

    def __init__(self, db: Db) -> None:
        self.db = db

    async def hit(self, key: str, window_ms: float) -> Window:
        # one statement: a window that has closed starts again at 1, an open one counts up
        row = await self.db.fetchrow(
            """
            insert into rate_counters (key, count, expires_at)
            values (:key, 1, now() + (CAST(:ms AS double precision) / 1000) * interval '1 second')
            on conflict (key) do update set
                count = case when rate_counters.expires_at <= now() then 1 else rate_counters.count + 1 end,
                expires_at = case when rate_counters.expires_at <= now()
                                  then excluded.expires_at else rate_counters.expires_at end
            returning count, (extract(epoch from (expires_at - now())) * 1000)::bigint as left_ms
            """,
            {"key": key, "ms": window_ms},
        )
        if row is None:
            raise RuntimeError("rate_counters: the upsert returned no row")
        return Hit(count=int(row["count"]), resetInMs=int(row["left_ms"]))

    async def peek(self, key: str) -> Window | None:
        row = await self.db.fetchrow(
            """
            select count, (extract(epoch from (expires_at - now())) * 1000)::bigint as left_ms
            from rate_counters where key = :key and expires_at > now()
            """,
            {"key": key},
        )
        return None if row is None else Hit(count=int(row["count"]), resetInMs=int(row["left_ms"]))

    async def clear(self, key: str) -> None:
        await self.db.execute("delete from rate_counters where key = :key", {"key": key})


# how often a failing store may log, so an outage is one line a minute, not one per request
WARN_EVERY_MS = 60_000


class Counters:
    """The shared counters with this process's memory behind them. When Postgres cannot answer, the call is counted in
    memory instead and a warning is logged (at most once a minute): a database outage must neither turn every request
    away nor lock everyone out, and the limits then hold per process."""

    def __init__(self, db: Db, warn: Callable[[Any], None] | None = None) -> None:
        self.shared = DbCounters(db)
        self.memory = MemoryCounters()
        self.warn = warn or (lambda _err: None)
        self.last_warn = 0.0

    def _failed(self, err: BaseException) -> None:
        at = _clock_ms()
        if at - self.last_warn >= WARN_EVERY_MS:
            self.last_warn = at
            self.warn(err)

    async def hit(self, key: str, window_ms: float) -> Window:
        try:
            return await self.shared.hit(key, window_ms)
        except Exception as err:
            self._failed(err)
            return await self.memory.hit(key, window_ms)

    async def peek(self, key: str) -> Window | None:
        try:
            return await self.shared.peek(key)
        except Exception as err:
            self._failed(err)
            return await self.memory.peek(key)

    async def clear(self, key: str) -> None:
        # the memory copy goes too: it may hold counts from an outage
        await self.memory.clear(key)
        try:
            await self.shared.clear(key)
        except Exception as err:
            self._failed(err)


def create_db_counters(db: Db) -> DbCounters:
    return DbCounters(db)


def create_counters(db: Db, warn: Callable[[Any], None] | None = None) -> Counters:
    return Counters(db, warn)
