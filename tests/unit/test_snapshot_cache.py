"""Port of node-reference:server/test/snapshot-cache.test.ts (9 cases). White-box: qbase.share.snapshot_cache (module not built yet).

Contract chosen: create_snapshot_cache(db, ttl_ms=2000, max_entries=16, *, latest_snapshot, latest_snapshot_meta, clock, bus)
-> cache with `await get(diagram_id)`, `await version(diagram_id)` and close(). latest_snapshot(db, id) and
latest_snapshot_meta(db, id) are the async loaders (Node mocked diagrams/service.js); clock() is the time in ms (Node used
fake timers); bus has emit_publish(diagram_id, version) and on_publish(fn) -> off() (Node used the module-level emitPublish).
Entries are shared while younger than the ttl, dropped by a publish of their diagram, never kept after a failed read, and
at most max_entries diagrams are kept (oldest dropped).
"""

from __future__ import annotations

import asyncio

import pytest

from helpers import impl


class Calls:
    """An async loader that gives scripted answers (values or exceptions) and counts its calls."""

    def __init__(self, *answers, each=None) -> None:
        self.answers = list(answers)
        self.each = each
        self.count = 0

    async def __call__(self, _db, diagram_id):
        self.count += 1
        if self.each is not None:
            return self.each(diagram_id)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def snap(version: int) -> dict:
    return {"version": version, "title": f"v{version}", "content": {}, "publishedAt": 0}


class Clock:
    def __init__(self) -> None:
        self.now = 0

    def __call__(self) -> int:
        return self.now


def make(latest=None, meta=None, ttl=2_000, max_entries=16):
    sc = impl("qbase.share.snapshot_cache")
    events = impl("qbase.events")
    bus = events.create_event_bus()
    clock = Clock()
    cache = sc.create_snapshot_cache(
        object(),
        ttl,
        max_entries,
        latest_snapshot=latest or Calls(None),
        latest_snapshot_meta=meta or Calls(None),
        clock=clock,
        bus=bus,
    )
    return cache, bus, clock


class TestTheSharedSnapshotCache:
    def test_serves_one_read_to_every_viewer_within_the_ttl(self):
        latest = Calls(snap(1))
        cache, _bus, _clock = make(latest)

        async def go():
            a, b = await asyncio.gather(cache.get("d1"), cache.get("d1"))
            assert a is b
            assert latest.count == 1

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_reads_again_once_the_ttl_has_passed(self):
        latest = Calls(snap(1), snap(2))
        cache, _bus, clock = make(latest)

        async def go():
            assert (await cache.get("d1"))["version"] == 1
            clock.now += 2_001
            assert (await cache.get("d1"))["version"] == 2

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_drops_the_entry_on_a_publish_so_a_viewer_told_of_it_never_gets_the_old_version(self):
        latest = Calls(snap(1), snap(2))
        cache, bus, _clock = make(latest, ttl=60_000)

        async def go():
            assert (await cache.get("d1"))["version"] == 1
            bus.emit_publish("d1", 2)
            assert (await cache.get("d1"))["version"] == 2
            # another diagram's publish leaves it alone
            bus.emit_publish("other", 9)
            await cache.get("d1")
            assert latest.count == 2

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_does_not_serve_a_failed_read_again(self):
        latest = Calls(RuntimeError("db down"), snap(1))
        cache, _bus, _clock = make(latest, ttl=60_000)

        async def go():
            with pytest.raises(RuntimeError, match="db down"):
                await cache.get("d1")
            # let the handler forget the entry
            await asyncio.sleep(0)
            assert (await cache.get("d1"))["version"] == 1

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_keeps_at_most_max_entries_diagrams(self):
        latest = Calls(each=lambda diagram_id: snap(int(diagram_id[1:])))
        cache, _bus, _clock = make(latest, ttl=60_000, max_entries=2)

        async def go():
            await cache.get("d1")
            await cache.get("d2")
            await cache.get("d3")
            before = latest.count
            await cache.get("d3")
            await cache.get("d2")
            assert latest.count == before
            # d1 was the oldest and was dropped
            await cache.get("d1")
            assert latest.count == before + 1

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_stops_listening_and_forgets_everything_on_close(self):
        latest = Calls(snap(1))
        cache, bus, _clock = make(latest, ttl=60_000)

        async def go():
            await cache.get("d1")
            assert any(bus._listeners.values())  # it is listening
            cache.close()
            assert bus._listeners == {"publish": [], "link": [], "lock": []}
            await cache.get("d1")
            assert latest.count == 2

        asyncio.run(go())


class TestVersionForTheHeartbeat:
    def test_is_the_newest_number_shared_within_the_ttl_and_without_the_content(self):
        latest = Calls(snap(1))
        meta = Calls({"version": 7, "publishedAt": 0, "contentHash": "h"})
        cache, _bus, _clock = make(latest, meta)

        async def go():
            assert await asyncio.gather(cache.version("d1"), cache.version("d1")) == [7, 7]
            assert meta.count == 1
            assert latest.count == 0

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_is_none_before_anything_is_published_and_is_read_again_after_a_publish(self):
        meta = Calls(None, {"version": 1, "publishedAt": 0, "contentHash": "h"})
        cache, bus, _clock = make(meta=meta, ttl=60_000)

        async def go():
            assert await cache.version("d1") is None
            bus.emit_publish("d1", 1)
            assert await cache.version("d1") == 1

        try:
            asyncio.run(go())
        finally:
            cache.close()

    def test_does_not_serve_a_failed_read_again(self):
        meta = Calls(RuntimeError("db down"), {"version": 3, "publishedAt": 0, "contentHash": "h"})
        cache, _bus, _clock = make(meta=meta, ttl=60_000)

        async def go():
            with pytest.raises(RuntimeError, match="db down"):
                await cache.version("d1")
            await asyncio.sleep(0)
            assert await cache.version("d1") == 3

        try:
            asyncio.run(go())
        finally:
            cache.close()
