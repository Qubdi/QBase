"""White-box part of node-reference:server/test/server-wiring.test.ts (1 of 6 cases; the other 5 are black-box in
tests/blackbox/test_server_wiring.py). Module not built yet.

OWNER: an unhandled error cannot be raised from outside the process, so this case needs a contract for the Python
entry point. Chosen here: `qbase_server.server.crash_handler(log_error, shutdown)` returns a function `on_error(kind,
exc)`; it logs the error with the kind ('unhandled rejection' or 'uncaught exception') and starts the shutdown with
crashed=True, so the exit code is 1. `shutdown` is the function made by qbase_server.shutdown.create_shutdown.
"""

from __future__ import annotations

import asyncio

from helpers import impl


def test_closes_the_same_way_and_exits_1_on_an_unhandled_rejection_or_exception():
    server = impl("qbase_server.server")
    logged: list[tuple] = []
    shut: list[tuple] = []

    async def shutdown(signal_name, crashed=False):
        shut.append((signal_name, crashed))

    on_error = server.crash_handler(lambda *a, **k: logged.append((a, k)), shutdown)
    asyncio.run(on_error("unhandled rejection", RuntimeError("nobody caught this")))
    assert any("unhandled rejection" in str(item) and "nobody caught this" in str(item) for item in logged)
    assert shut == [("unhandledRejection", True)]
