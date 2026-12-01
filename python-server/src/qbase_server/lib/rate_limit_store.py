"""Port of node-reference:server/src/lib/rate-limit-store.ts: a store for a per-address rate limiter that keeps its counts in the
shared counters, so the limit holds across every server process.

The limiter's contract is callback-style (`incr(key, cb, time_window)`, `read(key, cb)`, `child(params)`), kept as the
tests state it; the callbacks are called from the running event loop. The counts of one route are told apart from
another's by its method and path (`ip:<METHODS>:<url>:<key>`), the same in every process."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

Done = Callable[..., None]


def _as_error(reason: BaseException) -> Exception:
    return reason if isinstance(reason, Exception) else Exception(str(reason))


def shared_rate_limit_store(counters: Any) -> type:
    class SharedRateLimitStore:
        def __init__(self, _params: Any = None) -> None:
            self.scope = "global"

        def incr(self, key: str, cb: Done, time_window: float) -> None:
            self._run(
                counters.hit(f"ip:{self.scope}:{key}", time_window),
                cb,
                lambda r: {"current": r["count"], "ttl": r["resetInMs"]},
            )

        def read(self, key: str, cb: Done) -> None:
            self._run(
                counters.peek(f"ip:{self.scope}:{key}"),
                cb,
                lambda r: {"current": r["count"] if r else 0, "ttl": r["resetInMs"] if r else 0},
            )

        def child(self, params: Any) -> SharedRateLimitStore:
            info = (params or {}).get("routeInfo") or {}
            store = SharedRateLimitStore(params)
            method = info.get("method")
            method_text = ",".join(method) if isinstance(method, list) else (method or "")
            store.scope = f"{method_text}:{info.get('url') or ''}"
            return store

        @staticmethod
        def _run(awaitable: Any, cb: Done, shape: Callable[[Any], dict[str, Any]]) -> None:
            async def go() -> None:
                try:
                    result = await awaitable
                except BaseException as err:
                    cb(_as_error(err))
                    return
                cb(None, shape(result))

            asyncio.get_running_loop().create_task(go())

    return SharedRateLimitStore
