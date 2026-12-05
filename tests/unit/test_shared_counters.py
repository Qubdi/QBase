"""White-box half of node-reference:server/test/shared-counters.test.ts (12 of 14 cases; the 2 cross-process limit cases are black-box
in tests/blackbox/test_shared_limits.py). Modules not built yet.

Contract chosen for the Python modules (all coroutines are awaited inside `asyncio.run`):
  qbase.db.client.create_db(url) -> db with `await db.close()`; each call makes its own pool (a second "process")
  qbase.lib.counters: create_db_counters(db), create_memory_counters(now=callable), create_counters(db, warn);
      a store has `await hit(key, window_ms) -> Hit(count, reset_in_ms)`, `await peek(key) -> Hit | None`,
      `await clear(key)`
  qbase.lib.failure_throttle.create_failure_throttle(max, window_ms, store, name) with
      `await record_failure(key) -> bool`, `await blocked_for(key) -> int`, `await reset(key)`
  qbase.drift.service.hold_drift_lock(db, diagram_id) -> release coroutine function, or None when held elsewhere
  qbase.maintenance.purge_expired_counters(db) -> number of rows deleted
Node's "account-lockout across processes" case is not in this file (dropped in the manifest).
"""

from __future__ import annotations

import asyncio
import contextlib
import time

import psycopg
import pytest

from helpers import impl


def mod(name: str):
    return impl(f"qbase.{name}")


@contextlib.asynccontextmanager
async def two_dbs(url: str):
    a = mod("db.client").create_db(url)
    b = mod("db.client").create_db(url)
    try:
        yield a, b
    finally:
        await b.close()
        await a.close()


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def pg(database_url: str):
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("delete from rate_counters")
        yield conn


class TestCounterStore:
    def test_sec_036_holds_a_window_of_30_days_longer_than_a_32_bit_count_of_milliseconds(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                store = mod("lib.counters").create_db_counters(a)
                month = 30 * 86_400_000
                first = await store.hit("t:month", month)
                assert first.count == 1
                assert first.reset_in_ms > month - 60_000
                seen = await store.peek("t:month")
                assert seen.count == 1
                assert seen.reset_in_ms > month - 60_000
                await store.clear("t:month")

        run(go())

    def test_counts_up_inside_a_window_and_reports_the_time_left(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                store = mod("lib.counters").create_db_counters(a)
                assert (await store.hit("t:up", 60_000)).count == 1
                second = await store.hit("t:up", 60_000)
                assert second.count == 2
                assert 55_000 < second.reset_in_ms <= 60_000
                assert (await store.peek("t:up")).count == 2
                # a peek counts nothing
                assert (await store.peek("t:up")).count == 2

        run(go())

    def test_starts_again_at_one_once_the_window_has_closed(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                store = mod("lib.counters").create_db_counters(a)
                await store.hit("t:expire", 60_000)
                await store.hit("t:expire", 60_000)
                # close the window now instead of waiting for it
                pg.execute("update rate_counters set expires_at = now() - interval '1 second' where \"key\" = 't:expire'")
                assert await store.peek("t:expire") is None
                assert (await store.hit("t:expire", 60_000)).count == 1

        run(go())

    def test_forgets_a_cleared_key(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                store = mod("lib.counters").create_db_counters(a)
                await store.hit("t:clear", 60_000)
                await store.clear("t:clear")
                assert await store.peek("t:clear") is None

        run(go())

    def test_counts_exactly_when_many_callers_hit_at_once_from_two_processes(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, b):
                sa = mod("lib.counters").create_db_counters(a)
                sb = mod("lib.counters").create_db_counters(b)
                results = await asyncio.gather(*[(sa if i % 2 else sb).hit("t:race", 60_000) for i in range(60)])
                assert sorted(r.count for r in results) == list(range(1, 61))
                assert (await sa.peek("t:race")).count == 60

        run(go())

    def test_behaves_the_same_in_memory(self):
        async def go():
            now = [1_000]
            store = mod("lib.counters").create_memory_counters(now=lambda: now[0])
            assert (await store.hit("k", 100)).count == 1
            assert (await store.hit("k", 100)).count == 2
            now[0] += 101
            assert await store.peek("k") is None
            assert (await store.hit("k", 100)).count == 1
            await store.clear("k")
            assert await store.peek("k") is None

        run(go())

    def test_deletes_the_windows_that_have_closed_and_keeps_the_open_ones(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                store = mod("lib.counters").create_db_counters(a)
                await store.hit("t:purge-old", 60_000)
                await store.hit("t:purge-live", 60_000)
                pg.execute("update rate_counters set expires_at = now() - interval '1 second' where \"key\" = 't:purge-old'")
                assert await mod("maintenance").purge_expired_counters(a) >= 1

        run(go())
        left = [r[0] for r in pg.execute('select "key" from rate_counters').fetchall()]
        assert "t:purge-live" in left
        assert "t:purge-old" not in left


class TestWhenPostgresCannotAnswer:
    def test_counts_in_memory_and_warns_once(self):
        class Down:
            async def execute(self, *_a, **_k):
                raise RuntimeError("database down")

        async def go():
            warnings: list[object] = []
            counters = mod("lib.counters").create_counters(Down(), lambda *a, **k: warnings.append(a))
            assert (await counters.hit("k", 60_000)).count == 1
            assert (await counters.hit("k", 60_000)).count == 2
            assert (await counters.peek("k")).count == 2
            await counters.clear("k")
            assert await counters.peek("k") is None
            # an outage is one line a minute, not one per call
            assert len(warnings) == 1

        run(go())


class TestFailureThrottle:
    def test_locks_a_key_on_every_process_once_the_failures_add_up(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, b):
                def make(db):
                    return mod("lib.failure_throttle").create_failure_throttle(
                        max=3, window_ms=60_000, store=mod("lib.counters").create_db_counters(db), name="test-throttle"
                    )

                one, two = make(a), make(b)
                assert await one.record_failure("who") is False
                assert await two.record_failure("who") is False
                assert await one.blocked_for("who") == 0
                # the third failure, counted on the other process, is the one that locks
                assert await two.record_failure("who") is True
                assert await one.blocked_for("who") > 0
                assert await two.blocked_for("who") > 0
                await one.reset("who")
                assert await two.blocked_for("who") == 0

        run(go())

    def test_keeps_two_throttles_apart_in_one_store(self, database_url, pg):
        async def go():
            async with two_dbs(database_url) as (a, _b):
                store = mod("lib.counters").create_db_counters(a)
                ft = mod("lib.failure_throttle").create_failure_throttle
                x = ft(max=1, window_ms=60_000, store=store, name="x")
                y = ft(max=1, window_ms=60_000, store=store, name="y")
                await x.record_failure("same")
                assert await x.blocked_for("same") > 0
                assert await y.blocked_for("same") == 0

        run(go())


class TestDriftCheckLock:
    def test_lets_one_process_hold_a_diagram_at_a_time_and_frees_it_when_released(self, database_url):
        async def go():
            hold = mod("drift.service").hold_drift_lock
            async with two_dbs(database_url) as (a, b):
                diagram = "11111111-1111-4111-8111-111111111111"
                release = await hold(a, diagram)
                assert release is not None
                assert await hold(b, diagram) is None
                # another diagram is free
                other = await hold(b, "22222222-2222-4222-8222-222222222222")
                assert other is not None
                await release()
                again = await hold(b, diagram)
                assert again is not None
                await again()
                await other()

        run(go())

    def test_frees_the_lock_when_the_holding_connection_is_lost_without_crashing(self, database_url):
        async def go():
            hold = mod("drift.service").hold_drift_lock
            diagram = "33333333-3333-4333-8333-333333333333"
            holder_db = mod("db.client").create_db(database_url)
            async with two_dbs(database_url) as (a, _b):
                try:
                    release = await hold(holder_db, diagram)
                    assert release is not None
                    assert await hold(a, diagram) is None
                    # the holder's connection dies, as when its process or the network does
                    with psycopg.connect(database_url, autocommit=True) as conn:
                        rows = conn.execute(
                            "select pid from pg_locks where locktype = 'advisory' and granted "
                            "and ((classid::bigint << 32) | objid::bigint) = hashtextextended(%s, 0)",
                            (f"drift:{diagram}",),
                        ).fetchall()
                        assert len(rows) == 1
                        for (pid,) in rows:
                            conn.execute("select pg_terminate_backend(%s)", (pid,))
                    taken = None
                    for _ in range(100):  # the server drops the dead holder's lock a moment after
                        taken = await hold(a, diagram)
                        if taken is not None:
                            break
                        await asyncio.sleep(0.05)
                    assert taken is not None
                    await taken()
                    # releasing on the dead connection must not raise
                    await release()
                finally:
                    with contextlib.suppress(Exception):
                        await holder_db.close()

        run(go())
