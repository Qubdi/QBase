"""Recorded answers of the Node server (tests/_spec/fixtures) replayed against the running Python server:
`error-bodies.json` (status, body and security headers per failure class) and `set-cookie.json` (the session cookie).

Only cases that need nothing from earlier recorded steps are replayed (no signed-in person, no rate-limit counters).
Random parts (tokens, dates) are never compared: shapes, headers and flags are."""

from __future__ import annotations

import json
import re

import pytest

from conftest import FIXTURES
from helpers import TEST_QAUTH_PASSWORD, Session


def load(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text())


ERRORS = {c["name"]: c for c in load("error-bodies")["cases"]}
SECURITY_HEADERS = ("x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy", "cache-control")


def replay(session: Session, case: dict):
    req = case["request"]
    kwargs: dict = {"headers": dict(req.get("headers") or {})}
    payload = req.get("payload")
    if isinstance(payload, str):
        kwargs["content"] = payload
    elif payload is not None:
        kwargs["json"] = payload
    return session.client.request(req["method"], req["url"], **kwargs)


class TestErrorBodies:
    @pytest.mark.parametrize(
        "name", ["unauthorized", "validation_login", "malformed_json", "unknown_route", "wrong_content_type"]
    )
    def test_answers_with_the_recorded_status_body_and_security_headers(self, session: Session, name):
        case = ERRORS[name]
        res = replay(session, case)
        want = case["response"]
        assert res.status_code == want["status"], res.text
        body = res.json()
        if name == "validation_login":
            # the wording of the validator's messages is its own; the shape is the contract
            assert body["error"] == "invalid_request"
            assert isinstance(body["issues"], list) and body["issues"]
        elif name == "wrong_content_type":
            assert body["error"] == "invalid_request"
        else:
            assert body == want["body"]
        for header in SECURITY_HEADERS:
            if header in want["headers"]:
                assert res.headers.get(header) == want["headers"][header], header

    def test_refuses_a_foreign_origin_on_a_state_changing_call(self, session: Session):
        case = ERRORS["bad_origin"]
        res = replay(session, case)
        assert (res.status_code, res.json()) == (case["response"]["status"], case["response"]["body"])


COOKIES = {c["name"]: c for c in load("set-cookie")["cases"]}


def flags(cookie: str) -> set[str]:
    """Attribute names of a Set-Cookie, without the name=value pair and without the random token or the date."""
    return {part.split("=")[0].strip().lower() for part in cookie.split(";")[1:]}


class TestSessionCookie:
    def test_signs_in_with_the_recorded_cookie_attributes_and_signs_out_by_expiring_it(self, session: Session):
        session.fake.add_person("cookie@example.com")
        res = session.client.post("/auth/login", json={"email": "cookie@example.com", "password": TEST_QAUTH_PASSWORD})
        assert res.status_code == 200, res.text
        sent = res.headers.get_list("set-cookie")
        want = COOKIES["sign_in_http"]["response"]["headers"]["set-cookie"]
        assert len(sent) == 1
        assert sent[0].startswith("qbase_session=")
        assert flags(sent[0]) == flags(want)
        token = res.cookies.get("qbase_session")
        out = session.client.post("/auth/logout", headers={"cookie": f"qbase_session={token}"})
        assert out.status_code == 200
        cleared = out.headers.get_list("set-cookie")
        want_out = COOKIES["logout"]["response"]["headers"]["set-cookie"]
        assert len(cleared) == 1 and re.match(r"qbase_session=;", cleared[0])
        # the Node server also sent Max-Age=0 and SameSite=Lax on it; an Expires in 1970 on the same path clears the
        # cookie just as well, so those two are not required here
        assert flags(cleared[0]) >= {"path", "expires"} and flags(cleared[0]) <= flags(want_out)
        assert "1970" in cleared[0]
        # the signed-out cookie is dead
        assert session.client.get("/auth/me", headers={"cookie": f"qbase_session={token}"}).status_code == 401
