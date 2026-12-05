"""Port of node-reference:server/src/share/snapshot-cache.ts: the latest snapshot of a diagram, shared for a moment.

One publish makes every live viewer of the diagram fetch it again at once; they all get the one read instead of a query
each. A publish (made here or by another replica) drops the entry first, so a viewer told about a new version never gets the
old one: this listener is registered before the viewers' own."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from qbase.db.client import Db
from qbase.diagrams.service import latest_snapshot as _latest_snapshot
from qbase.diagrams.service import latest_snapshot_meta as _latest_snapshot_meta
from qbase.events import default_bus

Loader = Callable[[Db, str], Awaitable[Any]]


class SnapshotCache:
    def __init__(
        self,
        db: Db,
        ttl_ms: float,
        max_entries: int,
        latest_snapshot: Loader,
        latest_snapshot_meta: Loader,
        clock: Callable[[], float],
        bus: Any,
    ) -> None:
        self.db, self.ttl_ms, self.max_entries, self.clock = db, ttl_ms, max_entries, clock
        self._load_snapshot, self._load_meta = latest_snapshot, latest_snapshot_meta
        self.entries: dict[str, tuple[float, asyncio.Future[Any]]] = {}
        # the newest version number alone, for the heartbeats: a read without the content
        self.versions: dict[str, tuple[float, asyncio.Future[Any]]] = {}
        self._stop = bus.on_publish(self._dropped)

    def _dropped(self, diagram_id: str, _version: int) -> None:
        self.entries.pop(diagram_id, None)
        self.versions.pop(diagram_id, None)

    def _shared(
        self, store: dict[str, tuple[float, asyncio.Future[Any]]], diagram_id: str, load: Callable[[], Awaitable[Any]]
    ) -> asyncio.Future[Any]:
        now = self.clock()
        hit = store.get(diagram_id)
        if hit is not None and now - hit[0] < self.ttl_ms:
            return hit[1]
        task = asyncio.ensure_future(load())
        store[diagram_id] = (now, task)

        def failed(done: asyncio.Future[Any]) -> None:
            # a failed read must not be served again
            if done.cancelled() or done.exception() is not None:
                current = store.get(diagram_id)
                if current is not None and current[1] is done:
                    del store[diagram_id]

        task.add_done_callback(failed)
        # content can be large: keep few entries, and only fresh ones
        for key in [k for k, v in store.items() if now - v[0] >= self.ttl_ms]:
            del store[key]
        while len(store) > self.max_entries:
            del store[next(iter(store))]
        return task

    async def version(self, diagram_id: str) -> int | None:
        """The newest published version of a diagram, shared for a moment like the snapshot. A heartbeat tells a viewer this
        number, so a publish it missed while the listening connection was down still reaches it."""

        async def load() -> int | None:
            row = await self._load_meta(self.db, diagram_id)
            return None if row is None else row["version"]

        # shielded: one viewer's cancelled request must not cancel the read the others wait on
        result: int | None = await asyncio.shield(self._shared(self.versions, diagram_id, load))
        return result

    async def get(self, diagram_id: str) -> Any:
        return await asyncio.shield(
            self._shared(self.entries, diagram_id, lambda: self._load_snapshot(self.db, diagram_id))
        )

    def close(self) -> None:
        self._stop()
        self.entries.clear()
        self.versions.clear()


def create_snapshot_cache(
    db: Db,
    ttl_ms: float = 2_000,
    max_entries: int = 16,
    *,
    latest_snapshot: Loader = _latest_snapshot,
    latest_snapshot_meta: Loader = _latest_snapshot_meta,
    clock: Callable[[], float] | None = None,
    bus: Any = None,
) -> SnapshotCache:
    return SnapshotCache(
        db,
        ttl_ms,
        max_entries,
        latest_snapshot,
        latest_snapshot_meta,
        clock or (lambda: time.time() * 1000),
        bus or default_bus,
    )
