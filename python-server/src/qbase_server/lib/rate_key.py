"""Port of node-reference:server/src/lib/rate-key.ts: the keys limits count under, and the per-user allowance shared by routes."""

from __future__ import annotations

import hashlib
import ipaddress
from collections.abc import Awaitable, Callable
from typing import Any

from qbase_server.auth.sessions import session_token_of
from qbase_server.lib.counters import CounterStore, create_memory_counters


def address_key(ip: str) -> str:
    """The key a client address is counted under. An IPv6 customer holds a whole /64 (or more), so counting each
    address would give one client billions of fresh buckets: IPv6 is cut to its /64 prefix. IPv4, and an IPv6 address
    that wraps one (::ffff:a.b.c.d), count as the IPv4 address."""
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if not isinstance(addr, ipaddress.IPv6Address):
        return ip
    b = addr.packed
    if all(x == 0 for x in b[:10]) and b[10] == 0xFF and b[11] == 0xFF:
        return ".".join(str(x) for x in b[12:])
    groups = [format((b[i] << 8) | b[i + 1], "x") for i in (0, 2, 4, 6)]
    return ":".join(groups) + "::/64"


def user_rate_key(req: Any) -> str:
    """Rate-limit bucket for a signed-in user: their session, hashed so the raw token never sits in the limiter's
    memory. Without a session cookie the client address is used."""
    token = session_token_of(req.cookies, req.protocol == "https")
    if token:
        return f"session:{hashlib.sha256(token.encode()).hexdigest()[:24]}"
    return f"ip:{address_key(req.ip)}"


RequestHook = Callable[[Any, Any], Awaitable[Any]]


def shared_user_limit(max_calls: int, window_ms: int = 60_000, name: str | None = None) -> RequestHook:
    """One per-user allowance of `max_calls` calls a minute that several routes draw from (the rate-limit plugin counts
    every route on its own). The calls are counted in the app's shared counters (`req.server.counters`), so the
    allowance holds across every server process; without them it counts in this process's memory. `name` tells this
    allowance from another in the shared store."""
    name = name or f"limit:{max_calls}:{window_ms}"
    own = create_memory_counters()

    async def hook(req: Any, reply: Any) -> Any:
        user = getattr(req, "user", None)
        key = f"user:{user['id']}" if user else user_rate_key(req)
        server = getattr(req, "server", None)
        store: CounterStore = getattr(server, "counters", None) or own
        result = await store.hit(f"rate:{name}:{key}", window_ms)
        if result["count"] > max_calls:
            wait = max(1, -(-result["resetInMs"] // 1000))
            return (
                reply.code(429)
                .header("retry-after", wait)
                .send({"statusCode": 429, "error": "Too Many Requests", "message": "Rate limit exceeded, retry later"})
            )
        return None

    return hook
