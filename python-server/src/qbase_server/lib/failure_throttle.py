"""Port of server/src/lib/failure-throttle.ts: counts failures per key (an email address, an account) and blocks the
key once it has `max` of them inside `window_ms`, until the window has passed since the first one. Slows guessing of
one account from many addresses, which a per-address limit cannot. The counts live in `store` (shared by every server
process when it is the database-backed one)."""

from __future__ import annotations

from qbase_server.lib.counters import CounterStore, create_memory_counters


class FailureThrottle:
    def __init__(
        self,
        max_failures: int,
        window_ms: float,
        store: CounterStore | None = None,
        max_keys: int = 10_000,
        name: str = "failures",
    ) -> None:
        self.max = max_failures
        self.window_ms = window_ms
        self.store: CounterStore = store or create_memory_counters(max_keys)
        self.name = name

    def _key(self, key: str) -> str:
        return f"throttle:{self.name}:{key}"

    async def blocked_for(self, key: str) -> int:
        """Seconds until the key may try again, or 0 when it may now."""
        live = await self.store.peek(self._key(key))
        if live and live["count"] >= self.max:
            return max(1, -(-live["resetInMs"] // 1000))
        return 0

    async def record_failure(self, key: str) -> bool:
        """Counts one failure; true when this one is the one that locks the key."""
        result = await self.store.hit(self._key(key), self.window_ms)
        return result["count"] == self.max

    async def reset(self, key: str) -> None:
        await self.store.clear(self._key(key))


def create_failure_throttle(
    max_failures: int,
    window_ms: float,
    store: CounterStore | None = None,
    max_keys: int = 10_000,
    name: str = "failures",
) -> FailureThrottle:
    return FailureThrottle(max_failures, window_ms, store, max_keys, name)
