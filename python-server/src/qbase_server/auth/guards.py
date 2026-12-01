"""Port of node-reference:server/src/auth/guards.ts: the failure counters of what still asks for a password in QBase: the admin step-up
(QAuth checks the password; QBase counts the wrong ones). Signing in is throttled by QAuth."""

from __future__ import annotations

from fastapi.responses import JSONResponse

from qbase_server.config import Config
from qbase_server.lib.counters import CounterStore
from qbase_server.lib.failure_throttle import FailureThrottle


class AuthGuards:
    def __init__(self, config: Config, store: CounterStore | None = None) -> None:
        self.failures = FailureThrottle(
            config.auth_max_failures, config.auth_lockout_minutes * 60_000, store=store, name="address"
        )

    async def locked(self, key: str) -> JSONResponse | None:
        """The 429 answer while the key is locked out, else None."""
        wait = await self.failures.blocked_for(key)
        if wait == 0:
            return None
        return JSONResponse({"error": "too_many_attempts"}, status_code=429, headers={"retry-after": str(wait)})


def create_auth_guards(config: Config, store: CounterStore | None = None) -> AuthGuards:
    """One set per server. With a shared `store` (the app's database-backed counters) a lockout holds on every server
    process too; without one the counts stay in this process."""
    return AuthGuards(config, store)
