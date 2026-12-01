"""Orderly shutdown (port of node-reference:server/src/shutdown.ts).

`create_shutdown(deps)` returns an async `shutdown(signal, crashed=False)`. It runs once, however many signals arrive:
maintenance and the app stop together (a long clean-up pass must not hold the app open), then the events bridge, then
the database pool, then the process exits 0 (1 after a crash). A step that fails is logged, the pool is left alone and
the exit code is 1. A step that never finishes cannot hold the process: `force_after_ms` after the start it exits 1.

deps: stop_maintenance, close_app, close_pool (async, no arguments), stop_events (optional, async), exit (sync, takes
the code), log(message), log_error(message, err), force_after_ms (default 10_000).
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

DEFAULT_FORCE_AFTER_MS = 10_000


def create_shutdown(deps: dict[str, Any]) -> Callable[..., Awaitable[None]]:
    started = False

    async def shutdown(signal: str, crashed: bool = False) -> None:
        nonlocal started
        if started:
            return
        started = True
        deps["log"](f"{signal} received, shutting down")
        loop = asyncio.get_running_loop()
        forced = loop.call_later(deps.get("force_after_ms", DEFAULT_FORCE_AFTER_MS) / 1000, lambda: deps["exit"](1))
        code = 1 if crashed else 0
        try:
            await asyncio.gather(deps["stop_maintenance"](), deps["close_app"]())
            if deps.get("stop_events") is not None:
                await deps["stop_events"]()
            await deps["close_pool"]()
        except Exception as err:
            deps["log_error"]("shutdown failed", err)
            code = 1
        forced.cancel()
        deps["exit"](code)

    return shutdown
