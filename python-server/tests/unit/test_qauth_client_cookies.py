"""The QAuth client never keeps QAuth's cookies.

Found by the live check against a real QAuth (tools/qauth-integration): QAuth sets a refresh cookie for browsers, and a
client that sends it back on its next call makes QAuth treat a bearer call as a cookie one and answer 403 csrf_failed.
Node's fetch has no cookie jar; this is the same for the Python client."""

from __future__ import annotations

import asyncio

import httpx

from helpers import impl


def test_does_not_send_back_a_cookie_qauth_set():
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("cookie"))
        if request.url.path.endswith("/refresh"):
            return httpx.Response(
                200,
                json={"access_token": "a", "refresh_token": "r"},
                headers={"set-cookie": "qauth_refresh=secret; Path=/auth; HttpOnly"},
            )
        return httpx.Response(204)

    async def go() -> None:
        qauth = impl("qbase_server.auth.qauth")
        client = qauth.QauthClient("http://qauth.test", "c_qbase", transport=httpx.MockTransport(handler))
        await client.refresh("rt")
        await client.logout("at")
        await client.close()

    asyncio.run(go())
    assert seen == [None, None]
