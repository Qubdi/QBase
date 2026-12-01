"""Port of node-reference:server/test/rate-key.test.ts (4 cases). White-box: qbase_server.lib.rate_key, qbase_server.auth.sessions
(modules not built yet).

Contract chosen: `rate_key.shared_user_limit(max, window_ms=60_000, name=None)` returns an async hook `hook(req, reply)`.
`req` is any object with `user` (None or an object with `id`), `cookies` (dict), `ip` and `protocol`; with no `server`
attribute (no shared counters) the hook counts in its own in-memory counters, which read the clock through
`time.time()` (seconds), so a test can move time by patching `time.time`. Over the allowance the hook calls
`reply.code(429).header("retry-after", seconds).send(body)` (each returns the reply); under it, it does not touch the
reply. `sessions.SESSION_COOKIE` is the session cookie's name.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

from helpers import impl


def request(user_id, cookie=None):
    cookie_name = impl("qbase_server.auth.sessions").SESSION_COOKIE
    return SimpleNamespace(
        user={"id": user_id} if user_id else None,
        user_id=user_id,
        cookies={cookie_name: cookie} if cookie else {},
        ip="203.0.113.9",
        protocol="http",
    )


class Reply:
    """A reply that records what the hook did with it."""

    def __init__(self) -> None:
        self.status = 0
        self.headers: dict = {}

    def code(self, status):
        self.status = status
        return self

    def header(self, name, value):
        self.headers[name] = value
        return self

    def send(self, *_):
        return self


async def hit(hook, req) -> int:
    reply = Reply()
    await hook(req, reply)
    return reply.status


def shared_user_limit(*args):
    return impl("qbase_server.lib.rate_key").shared_user_limit(*args)


class TestSharedUserLimit:
    def test_counts_a_signed_in_user_once_whatever_session_or_cookie_they_use(self):
        async def go():
            hook = shared_user_limit(2)
            assert await hit(hook, request("u1", "session-a")) == 0
            assert await hit(hook, request("u1", "session-b")) == 0
            assert await hit(hook, request("u1", "session-c")) == 429
            # someone else has an allowance of their own
            assert await hit(hook, request("u2", "session-d")) == 0

        asyncio.run(go())

    def test_tells_the_caller_when_to_retry(self):
        async def go():
            hook = shared_user_limit(1)
            await hit(hook, request("u1"))
            reply = Reply()
            await hook(request("u1"), reply)
            assert reply.status == 429
            assert float(reply.headers["retry-after"]) > 0

        asyncio.run(go())

    def test_opens_a_new_window_for_each_user_when_theirs_has_closed_in_any_order(self, monkeypatch):
        import time

        now = [1_000_000]  # milliseconds, as Date.now() was; time.time() answers in seconds
        monkeypatch.setattr(time, "time", lambda: now[0] / 1000)  # vi.spyOn(Date, "now"), undone by monkeypatch

        async def go():
            hook = shared_user_limit(1, 60_000)

            await hit(hook, request("early"))  # window closes at +60 s
            now[0] += 30_000
            await hit(hook, request("late"))  # window closes at +90 s
            assert await hit(hook, request("early")) == 429
            assert await hit(hook, request("late")) == 429

            now[0] += 31_000  # +61 s: only the first window has closed
            assert await hit(hook, request("early")) == 0
            assert await hit(hook, request("late")) == 429

            now[0] += 30_000  # +91 s: the second has closed too
            assert await hit(hook, request("late")) == 0

        asyncio.run(go())

    def test_still_limits_a_request_that_has_no_user_by_its_session(self):
        async def go():
            hook = shared_user_limit(1)
            assert await hit(hook, request(None, "junk")) == 0
            assert await hit(hook, request(None, "junk")) == 429
            assert await hit(hook, request(None, "other")) == 0

        asyncio.run(go())
