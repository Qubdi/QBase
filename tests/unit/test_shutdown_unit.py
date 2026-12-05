"""Port of node-reference:server/test/shutdown.test.ts (6 cases). White-box: qbase.shutdown (module not built yet).

The manifest marks this node-specific and the owner decides whether Python keeps it; this port takes createShutdown's
order and forced exit literally.

Contract chosen: `shutdown.create_shutdown(deps)` (deps is a dict) returns an async `shutdown(signal, crashed=False)`.
deps keys: stop_maintenance and close_app and close_pool (async, no arguments), stop_events (optional async), exit
(sync, called with the code), log(message), log_error(message, err), force_after_ms (default 10_000). Like Node it runs
stop_maintenance and close_app together, then stop_events, then close_pool, and exits 0 (1 if crashed); it runs once;
a failing step logs through log_error, skips the pool and exits 1; after force_after_ms it calls exit(1).
Node's fake timers become short real waits (force_after_ms of a few hundred ms).
"""

from __future__ import annotations

import asyncio

from helpers import impl


def setup(**over):
    order: list[str] = []
    exits: list[int] = []
    log_errors: list[tuple] = []

    async def stop_maintenance():
        order.append("maintenance")

    async def close_app():
        order.append("app")

    async def close_pool():
        order.append("pool")

    deps = {
        "stop_maintenance": stop_maintenance,
        "close_app": close_app,
        "close_pool": close_pool,
        "exit": exits.append,
        "log": lambda message: None,
        "log_error": lambda message, err: log_errors.append((message, err)),
        **over,
    }
    shutdown = impl("qbase.shutdown").create_shutdown(deps)
    return shutdown, order, exits, log_errors


class TestCreateShutdown:
    def test_stops_maintenance_closes_the_app_then_the_pool_then_exits_0(self):
        async def go():
            shutdown, order, exits, _ = setup()
            await shutdown("SIGTERM")
            assert order == ["maintenance", "app", "pool"]
            assert exits == [0]

        asyncio.run(go())

    def test_starts_closing_the_app_while_a_long_clean_up_pass_is_still_running(self):
        async def go():
            order: list[str] = []
            gate = asyncio.Event()

            async def stop_maintenance():
                await gate.wait()
                order.append("maintenance done")

            async def close_app():
                order.append("app closed")

            async def close_pool():
                order.append("pool")

            shutdown, _, exits, _ = setup(
                stop_maintenance=stop_maintenance, close_app=close_app, close_pool=close_pool
            )
            done = asyncio.create_task(shutdown("SIGTERM"))
            for _ in range(10):  # advanceTimersByTimeAsync(0): let what is ready run
                await asyncio.sleep(0)
            # the app is closed already; the pool waits for the pass
            assert order == ["app closed"]
            gate.set()  # finishMaintenance()
            await done
            assert order == ["app closed", "maintenance done", "pool"]
            assert exits == [0]

        asyncio.run(go())

    def test_closes_in_order_after_an_unhandled_error_but_exits_1(self):
        async def go():
            shutdown, order, exits, _ = setup()
            await shutdown("unhandledRejection", True)
            assert order == ["maintenance", "app", "pool"]
            assert exits == [1]

        asyncio.run(go())

    def test_runs_once_however_many_signals_arrive(self):
        async def go():
            shutdown, order, exits, _ = setup()
            await asyncio.gather(shutdown("SIGTERM"), shutdown("SIGINT"))
            await shutdown("SIGTERM")
            assert order == ["maintenance", "app", "pool"]
            assert len(exits) == 1

        asyncio.run(go())

    def test_exits_1_and_still_reports_when_a_step_fails_without_closing_the_pool(self):
        async def go():
            async def close_app():
                raise RuntimeError("stuck")

            shutdown, order, exits, log_errors = setup(close_app=close_app)
            await shutdown("SIGTERM")
            assert order == ["maintenance"]
            assert log_errors  # logError was called
            assert exits == [1]

        asyncio.run(go())

    def test_forces_exit_1_when_a_step_never_finishes(self):
        async def go():
            async def close_app():
                await asyncio.Event().wait()  # never finishes

            # a fake clock: the timer is recorded instead of waited for, and fired by hand
            timers: list[tuple[float, object]] = []

            class Timer:
                def cancel(self):
                    pass

            loop = asyncio.get_running_loop()
            loop.call_later = lambda delay, callback: (timers.append((delay, callback)), Timer())[1]  # type: ignore[method-assign]
            shutdown, _, exits, _ = setup(close_app=close_app, force_after_ms=400)
            task = asyncio.create_task(shutdown("SIGTERM"))
            try:
                for _ in range(10):  # everything that can run, runs: the stuck step is the only thing left
                    await asyncio.sleep(0)
                assert [delay for delay, _ in timers] == [0.4]
                assert exits == []  # the deadline has not come
                timers[0][1]()  # it comes
                assert exits == [1]
            finally:
                task.cancel()

        asyncio.run(go())
