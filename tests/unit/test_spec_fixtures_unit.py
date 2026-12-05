"""Spec fixtures (tests/_spec/fixtures) that are replayed against the Python code with no server running: the sealed
values of the crypto box and the requests and answers of QAuth's REST API. The others are loaded by
tests/blackbox/test_spec_fixtures.py, tests/blackbox/test_drift.py and tests/migrations/test_migrations_table_fixture.py."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from conftest import FIXTURES
from helpers import impl


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


CRYPTO = load("crypto-box")


class TestCryptoBox:
    @pytest.mark.parametrize("case", CRYPTO["cases"][:-1], ids=lambda c: c["name"])
    def test_opens_every_value_sealed_by_the_node_server(self, case):
        box = impl("qbase.introspect.crypto_box").CryptoBox(case["secret"], case["purpose"])
        assert box.decrypt(case["sealed"], case["context"]) == case["plaintext"]

    def test_refuses_a_v3_value_opened_with_another_context(self):
        case = CRYPTO["cases"][-1]
        assert case["expect_error"] is True
        crypto = impl("qbase.introspect.crypto_box")
        with pytest.raises(crypto.CryptoError):
            crypto.CryptoBox(case["secret"], case["purpose"]).decrypt(case["sealed"], case["context"])

    @pytest.mark.parametrize("case", CRYPTO["refusals"], ids=lambda c: c["name"])
    def test_refuses_what_must_be_refused(self, case):
        crypto = impl("qbase.introspect.crypto_box")
        with pytest.raises(crypto.CryptoError):
            crypto.CryptoBox(case["secret"], case["purpose"]).decrypt(case["sealed"], case["context"])

    def test_seals_what_the_fixture_keys_open_again(self):
        box = impl("qbase.introspect.crypto_box").CryptoBox(CRYPTO["keys"]["secrets"], "webhook")
        assert box.decrypt(box.encrypt("x", "diagram-0001"), "diagram-0001") == "x"


QAUTH = load("qauth-rest")
IP = "203.0.113.7"


def steps(qauth):
    """The client call behind each recorded request, in the order they were recorded."""
    return [
        ("login_ok", lambda: qauth.login("plain@example.com", "Password-123!", IP)),
        ("login_wrong_password", lambda: qauth.login("plain@example.com", "nope", IP)),
        ("login_mfa_required", lambda: qauth.login("mfa@example.com", "Password-123!", IP)),
        ("mfa_wrong_code", lambda: qauth.verify_mfa("ticket-5", "000000", IP)),
        ("mfa_ok", lambda: qauth.verify_mfa("ticket-5", "123456", IP)),
        ("mfa_bad_ticket", lambda: qauth.verify_mfa("no-such-ticket", "123456", IP)),
        ("me_ok", lambda: qauth.me("at-3")),
        ("me_bad_token", lambda: qauth.me("no-such-token")),
        ("step_up_ok", lambda: qauth.step_up("at-3", "Password-123!")),
        ("step_up_wrong_password", lambda: qauth.step_up("at-3", "nope")),
        ("change_password_weak", lambda: qauth.change_password("at-3", "Password-123!", "short")),
        ("change_password_wrong_current", lambda: qauth.change_password("at-3", "nope", "A-longer-new-password-9!")),
        ("change_password_ok", lambda: qauth.change_password("at-3", "Password-123!", "A-longer-new-password-9!")),
        ("refresh_ok", lambda: qauth.refresh("rt-4", IP)),
        ("refresh_old_token_dead", lambda: qauth.refresh("rt-4", IP)),
        ("logout", lambda: qauth.logout("at-3")),
        ("login_locked", lambda: qauth.login("plain@example.com", "A-longer-new-password-9!", IP)),
        ("login_down", lambda: qauth.login("plain@example.com", "x", IP)),
    ]


def test_the_python_client_makes_the_recorded_requests_and_reads_the_recorded_answers():
    pairs = QAUTH["pairs"]
    sent: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        reply = pairs[len(sent) - 1].get("response")
        if reply is None or "status" not in reply:
            raise httpx.ConnectError("closed without an answer")
        body = reply["body"]
        return httpx.Response(reply["status"], headers=reply["headers"], content=b"" if body is None else json.dumps(body))

    qauth_module = impl("qbase.auth.qauth")

    async def go() -> dict:
        client = qauth_module.QauthClient("http://qauth.test", QAUTH["client_id"], transport=httpx.MockTransport(handler))
        out: dict = {}
        for name, call in steps(client):
            try:
                value = await call()
                out[name] = {"ok": value} if value is not None else {}
            except qauth_module.QauthError as err:
                out[name] = {
                    "error": {"status": err.status, "code": err.code, "retryAfter": err.retry_after, "extra": err.extra}
                }
        await client.close()
        return out

    results = asyncio.run(go())
    assert len(sent) == len(pairs)
    for request, pair in zip(sent, pairs, strict=True):
        want = pair["request"]
        assert request.method == want["method"]
        assert str(request.url) == want["path"].replace("{QAUTH_URL}", "http://qauth.test")
        for header, value in want["headers"].items():
            assert request.headers.get(header) == value, (want["path"], header)
        assert (json.loads(request.content) if request.content else None) == want.get("body")
    assert results == QAUTH["results"]
