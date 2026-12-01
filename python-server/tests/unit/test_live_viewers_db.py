"""The viewer-table half of node-reference:server/test/live-viewers.test.ts (7 of 8 cases; the two-process endpoint case is black-box in
tests/blackbox/test_live_viewers.py). White-box: qbase_server.share.viewers (module not built yet).

Contract chosen (coroutines run in `asyncio.run`; `create_db(url)` makes its own pool, so two calls are two "processes"):
  ViewerCaps(max_per_link, max_per_ip, ttl_ms)
  acquire_viewer(db, link_id, ip, caps, now=None) -> viewer id, or None when a cap is reached
  renew_viewer(db, viewer_id, link_id, ip, ttl_ms, now=None)   puts back a row the purge removed
  release_viewer(db, viewer_id)
  purge_expired_viewers(db) -> number of rows deleted
`now` is a timezone-aware datetime that replaces the clock.
"""

from __future__ import annotations

import asyncio
import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from helpers import impl


def viewers():
    return impl("qbase_server.share.viewers")


def caps(**over):
    values = {"max_per_link": 3, "max_per_ip": 5, "ttl_ms": 60_000, **over}
    return viewers().ViewerCaps(**values)


@contextlib.asynccontextmanager
async def two_dbs(url: str):
    a = impl("qbase_server.db.client").create_db(url)
    b = impl("qbase_server.db.client").create_db(url)
    try:
        yield a, b
    finally:
        await b.close()
        await a.close()


def link_id() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def pg(database_url: str):
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield conn


class TestLiveViewersCountedInPostgres:
    def test_holds_the_per_link_cap_across_two_processes(self, database_url):
        async def go():
            async with two_dbs(database_url) as (a, b):
                v, link, c = viewers(), link_id(), caps(max_per_link=2)
                assert await v.acquire_viewer(a, link, "10.0.0.1", c)
                assert await v.acquire_viewer(b, link, "10.0.0.2", c)
                assert await v.acquire_viewer(a, link, "10.0.0.3", c) is None
                assert await v.acquire_viewer(b, link, "10.0.0.4", c) is None

        asyncio.run(go())

    def test_holds_the_per_address_cap_over_every_link(self, database_url):
        async def go():
            async with two_dbs(database_url) as (a, b):
                v, ip, c = viewers(), "10.1.0.1", caps(max_per_ip=2)
                assert await v.acquire_viewer(a, link_id(), ip, c)
                assert await v.acquire_viewer(b, link_id(), ip, c)
                assert await v.acquire_viewer(a, link_id(), ip, c) is None
                assert await v.acquire_viewer(a, link_id(), "10.1.0.2", c)

        asyncio.run(go())

    def test_lets_exactly_the_cap_through_when_many_open_at_once_from_two_processes(self, database_url):
        async def go():
            async with two_dbs(database_url) as (a, b):
                v, link = viewers(), link_id()
                c = caps(max_per_link=4, max_per_ip=1000)
                results = await asyncio.gather(
                    *[v.acquire_viewer(a if i % 2 else b, link, f"10.2.0.{i}", c) for i in range(20)]
                )
                assert len([r for r in results if r]) == 4

        asyncio.run(go())

    def test_gives_the_slot_back_on_release(self, database_url):
        async def go():
            async with two_dbs(database_url) as (a, b):
                v, link, c = viewers(), link_id(), caps(max_per_link=1)
                viewer = await v.acquire_viewer(a, link, "10.3.0.1", c)
                assert await v.acquire_viewer(b, link, "10.3.0.2", c) is None
                await v.release_viewer(b, viewer)
                assert await v.acquire_viewer(b, link, "10.3.0.2", c)

        asyncio.run(go())

    def test_stops_counting_a_viewer_nobody_renewed_and_keeps_counting_one_that_is(self, database_url):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                v, link = viewers(), link_id()
                c = caps(max_per_link=1, ttl_ms=1000)
                t0 = datetime.now(timezone.utc)

                def at(ms: int):
                    return t0 + timedelta(milliseconds=ms)

                viewer = await v.acquire_viewer(a, link, "10.4.0.1", c, t0)
                # within its time: still counted
                assert await v.acquire_viewer(a, link, "10.4.0.2", c, at(500)) is None
                # renewed at 900 ms: counted until 1900 ms
                await v.renew_viewer(a, viewer, link, "10.4.0.1", c.ttl_ms, at(900))
                assert await v.acquire_viewer(a, link, "10.4.0.2", c, at(1500)) is None
                # never renewed again: gone after 1900 ms
                assert await v.acquire_viewer(a, link, "10.4.0.2", c, at(2000))

        asyncio.run(go())

    def test_puts_back_a_row_the_purge_removed_while_its_stream_lived(self, database_url, pg):
        link = link_id()

        async def go():
            async with two_dbs(database_url) as (a, _b):
                v = viewers()
                viewer = await v.acquire_viewer(a, link, "10.5.0.1", caps())
                await v.release_viewer(a, viewer)
                await v.renew_viewer(a, viewer, link, "10.5.0.1", 60_000)
                return str(viewer)

        viewer = asyncio.run(go())
        rows = pg.execute("select id from live_viewers where id = %s", (viewer,)).fetchall()
        assert len(rows) == 1

    def test_purges_expired_rows_only(self, database_url, pg):
        link = link_id()

        async def go():
            async with two_dbs(database_url) as (a, _b):
                v = viewers()
                old = datetime.now(timezone.utc) - timedelta(hours=1)
                await v.acquire_viewer(a, link, "10.6.0.1", caps(ttl_ms=1000), old)
                live = await v.acquire_viewer(a, link, "10.6.0.2", caps())
                assert await v.purge_expired_viewers(a) >= 1
                return str(live)

        live = asyncio.run(go())
        rows = pg.execute("select id from live_viewers where link_id = %s", (link,)).fetchall()
        assert [str(r[0]) for r in rows] == [live]
