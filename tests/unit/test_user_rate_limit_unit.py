"""Port of node-reference:server/test/user-rate-limit.test.ts (4 cases). White-box: qbase.main (module not built yet).

The all-routes allowance per user. Node's createTestApp(..., 5) passes the allowance straight to buildApp; Node has no
environment variable for it.

Contract chosen (owner-pending setting): `main.USER_RATE_LIMIT` (the default, 600 in Node) and `main.create_app(config)`
(async, ASGI app with an awaitable `close()`) reading the per-user allowance from the config key `user_rate_limit`
(`config` is the dict from qbase.config.load_config(env), extended with that key). Over the allowance a
signed-in user gets 429 with a Retry-After header; requests without a valid session are not counted. People sign in
through POST /auth/login against the fake QAuth (the first one becomes the administrator), the session is the
`qbase_session` cookie. The app is served in process through httpx.ASGITransport on one event loop kept for the class.
"""

from __future__ import annotations

import asyncio

import httpx
import pytest

from helpers import impl

PASSWORD = "Password-123!"


class Ctx:
    def __init__(self, loop, app, client, users):
        self.loop = loop
        self.app = app
        self.client = client
        self.users = users

    def run(self, coro):
        return self.loop.run_until_complete(coro)

    async def me(self, headers):
        return await self.client.get("/auth/me", headers=headers)


@pytest.fixture(scope="class")
def ctx(database_url, fake_qauth):
    main = impl("qbase.main")
    config_module = impl("qbase.config")
    fake_qauth.call("reset")
    loop = asyncio.new_event_loop()

    async def start():
        config = {
            **config_module.load_config({
                "DATABASE_URL": database_url, "LOG_LEVEL": "silent", "QAUTH_URL": fake_qauth.url,
                "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32,
                # Node's createTestApp raises the per-address sign-in allowance far above what a test spends
                "AUTH_RATE_LIMIT": "100000",
            }),
            "user_rate_limit": 5,
        }
        app = await main.create_app(config)
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        users = {}
        # the first account is the admin: both are set up before any test spends an allowance
        for name in ("busy", "calm"):
            email = f"{name}@example.com"
            fake_qauth.call("people", {"email": email, "password": PASSWORD})
            res = await client.post("/auth/login", json={"email": email, "password": PASSWORD})
            assert res.status_code == 200, res.text
            users[name] = {"cookie": f"qbase_session={res.cookies.get('qbase_session')}"}
            # Node's app.inject keeps no cookies; the client's jar would send the last sign-in's session with every call
            client.cookies.clear()
        return app, client, users

    app, client, users = loop.run_until_complete(start())
    yield Ctx(loop, app, client, users)

    async def stop():
        await client.aclose()
        await app.close()

    loop.run_until_complete(stop())
    loop.close()


class TestTheAllRoutesAllowancePerUser:
    def test_is_generous_by_default(self, ctx):
        assert impl("qbase.main").USER_RATE_LIMIT >= 300

    def test_holds_back_a_signed_in_user_who_goes_over_it_and_tells_them_when_to_retry(self, ctx):
        async def go():
            codes = []
            last = None
            for _ in range(8):
                last = await ctx.me(ctx.users["busy"])
                codes.append(last.status_code)
            first_429 = codes.index(429) if 429 in codes else -1
            # the allowance is 5 a window: five answers, then the sixth is held back
            assert first_429 == 5, codes
            # once held back, every call in the window is
            assert all(c == 429 for c in codes[first_429:])
            assert int(last.headers["retry-after"]) > 0

        ctx.run(go())

    def test_counts_each_user_on_their_own(self, ctx):
        res = ctx.run(ctx.me(ctx.users["calm"]))
        assert res.status_code == 200

    def test_does_not_count_calls_that_carry_no_session_however_many(self, ctx):
        async def go():
            for _ in range(20):
                assert (await ctx.client.get("/auth/setup-status")).status_code == 200
            for i in range(20):
                res = await ctx.me({"cookie": f"qbase_session=junk-{i}"})
                assert res.status_code == 401

        ctx.run(go())
