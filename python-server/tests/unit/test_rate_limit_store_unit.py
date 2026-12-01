"""Port of node-reference:server/test/rate-limit-store-unit.test.ts (9 cases). White-box: qbase_server.lib.rate_limit_store,
qbase_server.lib.counters, qbase_server.lib.pg_errors (modules not built yet).

Contract chosen: `counters.create_memory_counters()` returns a store with async `hit(key, window_ms)` ->
{"count", "resetInMs"}, `peek(key)` -> the same dict or None, `clear(key)`. `rate_limit_store.shared_rate_limit_store(
counters)` returns a class; `Store()` has callback-style `incr(key, cb, time_window)` and `read(key, cb)` (the rate-limit
plugin's contract, kept: `cb(err, res)` with res {"current", "ttl"}) and `child(params)` where params is
{"routeInfo": {"method": str | list, "url": str}}. Counter keys are `ip:<METHODS>:<url>:<key>` (the plugin-wide store
is `ip:global:<key>`). The callbacks are called from the running event loop. A counter failure reaches `cb` as an
Exception (the same object if it already is one, else Exception(str(reason))). `pg_errors.is_unique_violation(err)` and
`is_foreign_key_violation(err)` take what a driver raised, as a dict with "code" and "cause" keys (TS shape); a code
must be a str, and "cause" is followed up to two levels.
"""

from __future__ import annotations

import asyncio

from helpers import impl


def counters_module():
    return impl("qbase_server.lib.counters")


def shared_rate_limit_store(counters):
    return impl("qbase_server.lib.rate_limit_store").shared_rate_limit_store(counters)


async def call(fn):
    """Calls a callback-style store method and resolves with what it reported."""
    future = asyncio.get_running_loop().create_future()
    fn(lambda err, res=None: future.done() or future.set_result({"err": err, "res": res}))
    return await future


class NotAnError(BaseException):
    """Python cannot raise a bare string as JavaScript can reject with one: this stands for 'a rejection that is not
    an Error' (it is not an Exception either) and carries the text."""


class Failing:
    """A store whose every call fails with the given value."""

    def __init__(self, reason) -> None:
        self.reason = reason

    async def hit(self, *_):
        raise self.reason

    async def peek(self, *_):
        raise self.reason

    async def clear(self, *_):
        raise self.reason


class TestSharedRateLimitStore:
    def test_counts_hits_and_reads_them_back_without_counting(self):
        async def go():
            Store = shared_rate_limit_store(counters_module().create_memory_counters())
            store = Store()
            assert (await call(lambda cb: store.incr("203.0.113.1", cb, 60_000)))["res"]["current"] == 1
            assert (await call(lambda cb: store.incr("203.0.113.1", cb, 60_000)))["res"]["current"] == 2
            read = await call(lambda cb: store.read("203.0.113.1", cb))
            assert read["err"] is None
            assert read["res"]["current"] == 2
            assert read["res"]["ttl"] > 0
            # reading did not count
            assert (await call(lambda cb: store.read("203.0.113.1", cb)))["res"]["current"] == 2

        asyncio.run(go())

    def test_reads_an_address_it_has_never_seen_as_zero_with_no_time_left(self):
        async def go():
            Store = shared_rate_limit_store(counters_module().create_memory_counters())
            read = await call(lambda cb: Store().read("198.51.100.9", cb))
            assert read == {"err": None, "res": {"current": 0, "ttl": 0}}

        asyncio.run(go())

    def test_keeps_each_routes_count_apart_and_the_same_routes_together(self):
        async def go():
            counters = counters_module().create_memory_counters()
            Store = shared_rate_limit_store(counters)
            root = Store()
            login = root.child({"routeInfo": {"method": "POST", "url": "/auth/login"}})
            share = root.child({"routeInfo": {"method": "GET", "url": "/s/:token"}})
            # a second process builds its own child for the same route
            login_elsewhere = Store().child({"routeInfo": {"method": "POST", "url": "/auth/login"}})
            await call(lambda cb: login.incr("ip", cb, 60_000))
            await call(lambda cb: login.incr("ip", cb, 60_000))
            await call(lambda cb: share.incr("ip", cb, 60_000))
            assert (await call(lambda cb: login_elsewhere.read("ip", cb)))["res"]["current"] == 2
            assert (await call(lambda cb: share.read("ip", cb)))["res"]["current"] == 1
            # the plugin-wide store is a scope of its own
            assert (await call(lambda cb: root.read("ip", cb)))["res"]["current"] == 0

        asyncio.run(go())

    def test_names_a_route_with_several_methods_or_none_without_failing(self):
        async def go():
            counters = counters_module().create_memory_counters()
            Store = shared_rate_limit_store(counters)
            many = Store().child({"routeInfo": {"method": ["GET", "HEAD"], "url": "/x"}})
            bare = Store().child({})
            await call(lambda cb: many.incr("ip", cb, 60_000))
            await call(lambda cb: bare.incr("ip", cb, 60_000))
            assert (await counters.peek("ip:GET,HEAD:/x:ip"))["count"] == 1
            # no method and no path: the scope is just the separator
            assert (await counters.peek("ip:::ip"))["count"] == 1

        asyncio.run(go())

    def test_hands_a_failing_stores_error_to_the_plugin(self):
        async def go():
            boom = Exception("database down")
            Store = shared_rate_limit_store(Failing(boom))
            store = Store()
            assert (await call(lambda cb: store.incr("ip", cb, 1000)))["err"] is boom
            assert (await call(lambda cb: store.read("ip", cb)))["err"] is boom

        asyncio.run(go())

    def test_wraps_a_rejection_that_is_not_an_error(self):
        async def go():
            Store = shared_rate_limit_store(Failing(NotAnError("timeout")))
            store = Store()
            hit = await call(lambda cb: store.incr("ip", cb, 1000))
            assert isinstance(hit["err"], Exception)
            assert str(hit["err"]) == "timeout"
            read = await call(lambda cb: store.read("ip", cb))
            assert isinstance(read["err"], Exception)
            assert str(read["err"]) == "timeout"

        asyncio.run(go())


def is_unique_violation(err):
    return impl("qbase_server.lib.pg_errors").is_unique_violation(err)


def is_foreign_key_violation(err):
    return impl("qbase_server.lib.pg_errors").is_foreign_key_violation(err)


class TestPostgresErrorCodes:
    def test_finds_the_code_on_the_error_or_up_to_two_causes_down(self):
        assert is_unique_violation({"code": "23505"}) is True
        assert is_unique_violation({"cause": {"code": "23505"}}) is True
        assert is_unique_violation({"cause": {"cause": {"code": "23505"}}}) is True
        # deeper than that is not looked at
        assert is_unique_violation({"cause": {"cause": {"cause": {"code": "23505"}}}}) is False

    def test_tells_the_constraint_kinds_apart(self):
        assert is_unique_violation({"code": "23503"}) is False
        assert is_foreign_key_violation({"code": "23503"}) is True
        # `on delete restrict`
        assert is_foreign_key_violation({"cause": {"code": "23001"}}) is True
        assert is_foreign_key_violation({"code": "23505"}) is False

    def test_is_false_for_anything_that_is_not_a_coded_error(self):
        for err in [None, "boom", 23505, Exception("23505"), {}]:  # JS undefined has no Python twin: None covers it
            assert is_unique_violation(err) is False
            assert is_foreign_key_violation(err) is False
        # a code of another type is not the code
        assert is_unique_violation({"code": 23505}) is False
