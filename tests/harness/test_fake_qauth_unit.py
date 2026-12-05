"""Port of node-reference:server/test/fake-qauth.test.ts (6 cases). White-box: qbase.auth.qauth (module not built yet).

The standalone fake QAuth (tests/fake_qauth, the `fake_qauth` fixture) answers the way QBase's own QAuth client expects.

Contract chosen: `qauth.create_qauth_client(qauth_url=..., qauth_client_id=...)` returns the client with async
`login(email, password, ip)` -> {"kind": "ok", "tokens"} | {"kind": "mfa", "ticket"}, `verify_mfa(ticket, code, ip)`,
`refresh(refresh_token, ip)`, `me(access_token)`, `step_up(access_token, password, code)` and `change_password(
access_token, current, new, mfa_code)`. Tokens are {"accessToken", "refreshToken", ...} and a person is {"email",
"emailVerified", ...} (TS keys, as in test_qauth_mode_unit.py). `qauth.QauthError(status, code, retry_after=None,
extra=None)` is raised on refusal (`.status`, `.code`, `.retry_after`); an outage is status 0, code "unreachable".
The fake is driven over its /__test control endpoints (the fixture's `call`), not in process.
"""

from __future__ import annotations

import asyncio
import re

import httpx
import pytest

from conftest import TEST_QAUTH_CLIENT_ID
from helpers import impl


def make_client(fake_qauth):
    fake_qauth.call("reset")
    return impl("qbase.auth.qauth").create_qauth_client(
        qauth_url=fake_qauth.url, qauth_client_id=TEST_QAUTH_CLIENT_ID
    )


async def rejects(awaitable):
    """Node's `expect(p).rejects`: the QauthError the call raises."""
    qauth = impl("qbase.auth.qauth")
    with pytest.raises(qauth.QauthError) as info:
        await awaitable
    return info.value


class TestFakeQauthChecks:
    def test_refuses_a_sign_in_for_another_client_id(self, fake_qauth):
        async def go():
            client = impl("qbase.auth.qauth").create_qauth_client(qauth_url=fake_qauth.url, qauth_client_id="c_other")
            try:
                fake_qauth.call("reset")
                fake_qauth.call("people", {"email": "a@x.test", "password": "Pw-from-QAuth-1!"})
                with pytest.raises(impl("qbase.auth.qauth").QauthError):
                    await client.login("a@x.test", "Pw-from-QAuth-1!")
            finally:
                await client.close()

        asyncio.run(go())


    def test_lets_an_access_token_expire_and_ties_a_step_up_to_one_sign_in(self, fake_qauth):
        fake_qauth.call("reset")
        fake_qauth.call("people", {"email": "a@x.test", "password": "Pw-from-QAuth-1!"})

        def sign_in() -> dict:
            body = {"email": "a@x.test", "password": "Pw-from-QAuth-1!", "client_id": TEST_QAUTH_CLIENT_ID}
            return httpx.post(f"{fake_qauth.url}/auth/login", json=body).json()

        def me(token: str) -> int:
            return httpx.get(f"{fake_qauth.url}/auth/me", headers={"authorization": f"Bearer {token}"}).status_code

        first = sign_in()["access_token"]
        step = httpx.post(
            f"{fake_qauth.url}/auth/step-up",
            json={"password": "Pw-from-QAuth-1!"},
            headers={"authorization": f"Bearer {first}"},
        )
        assert step.status_code == 204
        invite = f"{fake_qauth.url}/auth/admin/projects/p/invitations"
        second = sign_in()["access_token"]
        # the step-up belongs to the first token only
        assert httpx.post(invite, json={}, headers={"authorization": f"Bearer {second}"}).status_code == 403
        assert httpx.post(invite, json={}, headers={"authorization": f"Bearer {first}"}).status_code == 201
        assert me(first) == 200
        fake_qauth.call("age", {"ms": 16 * 60_000})
        assert me(first) == 401


class TestToolsFakeQauth:
    def test_signs_a_person_in_and_says_who_they_are(self, fake_qauth):
        async def go():
            client = make_client(fake_qauth)
            fake_qauth.call("people", {"email": "a@x.test", "password": "Pw-from-QAuth-1!"})
            r = await client.login("a@x.test", "Pw-from-QAuth-1!", "203.0.113.9")
            if r["kind"] != "ok":
                raise AssertionError("expected tokens")
            me = await client.me(r["tokens"]["accessToken"])
            assert me["email"] == "a@x.test"
            assert me["emailVerified"] is True

        asyncio.run(go())

    def test_refuses_a_wrong_password_with_the_error_code_qbase_maps(self, fake_qauth):
        async def go():
            client = make_client(fake_qauth)
            fake_qauth.call("people", {"email": "a@x.test"})
            err = await rejects(client.login("a@x.test", "nope", "1.1.1.1"))
            assert err.status == 401
            assert err.code == "invalid_credentials"

        asyncio.run(go())

    def test_asks_for_the_second_step_then_accepts_the_code(self, fake_qauth):
        async def go():
            client = make_client(fake_qauth)
            fake_qauth.call("people", {"email": "a@x.test", "mfaCode": "123456"})
            r = await client.login("a@x.test", "Pw-from-QAuth-1!", "1.1.1.1")
            if r["kind"] != "mfa":
                raise AssertionError("expected a ticket")
            err = await rejects(client.verify_mfa(r["ticket"], "000000", "1.1.1.1"))
            assert err.code == "invalid_code"
            tokens = await client.verify_mfa(r["ticket"], "123456", "1.1.1.1")
            assert re.search(r"^at-", tokens["accessToken"])

        asyncio.run(go())

    def test_rotates_the_refresh_token_and_ends_sign_ins_on_request(self, fake_qauth):
        async def go():
            client = make_client(fake_qauth)
            qauth = impl("qbase.auth.qauth")
            fake_qauth.call("people", {"email": "a@x.test"})
            r = await client.login("a@x.test", "Pw-from-QAuth-1!", "1.1.1.1")
            if r["kind"] != "ok":
                raise AssertionError("expected tokens")
            nxt = await client.refresh(r["tokens"]["refreshToken"], "1.1.1.1")
            err = await rejects(client.refresh(r["tokens"]["refreshToken"], "1.1.1.1"))
            assert isinstance(err, qauth.QauthError)
            fake_qauth.call("end-sign-ins", {"email": "a@x.test"})
            err = await rejects(client.refresh(nxt["refreshToken"], "1.1.1.1"))
            assert err.status == 401

        asyncio.run(go())

    def test_answers_a_lockout_with_retry_after_and_an_outage_as_unreachable(self, fake_qauth):
        async def go():
            client = make_client(fake_qauth)
            fake_qauth.call("people", {"email": "a@x.test"})
            fake_qauth.call("state", {"locked": True})
            err = await rejects(client.login("a@x.test", "x", "1.1.1.1"))
            assert err.status == 429
            assert err.retry_after == 30
            fake_qauth.call("state", {"locked": False, "down": True})
            err = await rejects(client.login("a@x.test", "x", "1.1.1.1"))
            assert err.status == 0
            assert err.code == "unreachable"

        asyncio.run(go())

    def test_checks_the_password_and_the_code_for_step_up_and_change_password(self, fake_qauth):
        async def go():
            client = make_client(fake_qauth)
            fake_qauth.call("people", {"email": "a@x.test", "mfaCode": "123456"})
            login = await client.login("a@x.test", "Pw-from-QAuth-1!", "1.1.1.1")
            if login["kind"] != "mfa":
                raise AssertionError("expected a ticket")
            t = await client.verify_mfa(login["ticket"], "123456", "1.1.1.1")
            # `undefined` in TS: no code given
            err = await rejects(client.step_up(t["accessToken"], "Pw-from-QAuth-1!", None))
            assert err.code == "mfa_code_required"
            await client.step_up(t["accessToken"], "Pw-from-QAuth-1!", "123456")
            err = await rejects(client.change_password(t["accessToken"], "Pw-from-QAuth-1!", "short", "123456"))
            assert err.status == 422
            assert err.code == "weak_password"
            await client.change_password(t["accessToken"], "Pw-from-QAuth-1!", "A-much-longer-new-one-1!", "123456")

        asyncio.run(go())
