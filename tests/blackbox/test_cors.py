"""Port of node-reference:server/test/cors.test.ts (7 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. Node built a new app per
case with a corsOrigin; here each settings group is a class with its own `config` marker (CORS_ORIGIN; an empty value
is "no origin configured", as the server trims it to null).
"""

from __future__ import annotations

import pytest

from helpers import Session

ORIGIN = "https://editor.example.com"


@pytest.mark.config(CORS_ORIGIN=ORIGIN)
class TestCors:
    """describe('CORS'), the cases with a configured origin"""

    def test_answers_a_preflight_with_204_and_the_allowed_methods_headers_and_origin(self, session: Session):
        res = session.client.options(
            "/diagrams", headers={"origin": ORIGIN, "access-control-request-method": "PUT"}
        )
        assert res.status_code == 204
        assert res.headers.get("access-control-allow-origin") == ORIGIN
        assert res.headers.get("access-control-allow-credentials") == "true"
        assert res.headers.get("access-control-allow-methods") == "GET,POST,PUT,PATCH,DELETE,OPTIONS"
        assert res.headers.get("access-control-allow-headers") == "content-type,content-encoding"
        assert res.text == ""

    def test_answers_a_preflight_from_another_site_with_the_configured_origin_only(self, session: Session):
        res = session.client.options(
            "/diagrams", headers={"origin": "https://evil.example.com", "access-control-request-method": "PUT"}
        )
        assert res.headers.get("access-control-allow-origin") == ORIGIN
        assert "evil.example.com" not in " ".join(res.headers.values())

    def test_allows_exactly_the_configured_origin_never_a_wildcard_and_varies_on_origin(self, session: Session):
        for origin in [ORIGIN, "https://evil.example.com"]:
            res = session.client.get("/health", headers={"origin": origin})
            assert res.status_code == 200
            # the header names the one configured site whoever asks, so a browser
            # on any other site is refused by the browser itself
            assert res.headers.get("access-control-allow-origin") == ORIGIN
            assert res.headers.get("access-control-allow-origin") != "*"
            assert res.headers.get("access-control-allow-credentials") == "true"
            assert "origin" in res.headers.get("vary", "")

    def test_lets_the_editor_read_the_export_headers(self, session: Session):
        res = session.client.get("/health", headers={"origin": ORIGIN})
        assert (
            res.headers.get("access-control-expose-headers") == "x-row-count,x-truncated,content-disposition"
        )


@pytest.mark.config(CORS_ORIGIN="")
class TestCorsNoOrigin:
    """describe('CORS'), the case with corsOrigin: null"""

    def test_sends_no_cors_headers_when_no_origin_is_configured_and_does_not_answer_preflights(
        self, session: Session
    ):
        res = session.client.get("/health", headers={"origin": ORIGIN})
        assert res.headers.get("access-control-allow-origin") is None
        assert res.headers.get("access-control-allow-credentials") is None
        preflight = session.client.options("/diagrams", headers={"origin": ORIGIN})
        assert preflight.status_code != 204
        for name in ("allow-origin", "allow-methods", "allow-headers", "allow-credentials"):
            assert preflight.headers.get(f"access-control-{name}") is None, name


def login(s: Session, headers: dict[str, str], method: str = "POST"):
    return s.client.request(
        method,
        "/auth/login",
        headers=headers,
        json={"email": "a@example.com", "password": "nope-nope-nope"},
    )


@pytest.mark.config(CORS_ORIGIN=ORIGIN)
class TestOriginCheckWithOrigin:
    """describe('Origin check on changing requests'), the cases with a configured origin"""

    def test_refuses_a_changing_request_from_another_site_and_lets_the_editor_and_scripts_through(
        self, session: Session
    ):
        for method in ["POST", "PUT", "PATCH", "DELETE"]:
            res = session.client.request(method, "/auth/login", headers={"origin": "https://evil.example.com"})
            assert res.status_code == 403, method
            assert res.json()["error"] == "bad_origin"
        assert login(session, {"origin": "null"}).status_code == 403
        # the editor, and a client that sends no Origin at all, reach the route (bad credentials: 401)
        assert login(session, {"origin": ORIGIN}).status_code == 401
        assert login(session, {}).status_code == 401

    def test_does_not_look_at_reads_even_from_another_site(self, session: Session):
        res = session.client.get("/health", headers={"origin": "https://evil.example.com"})
        assert res.status_code == 200


@pytest.mark.config(CORS_ORIGIN="")
class TestOriginCheckNoOrigin:
    """describe('Origin check on changing requests'), the case with corsOrigin: null"""

    def test_with_no_cors_origin_set_only_the_same_host_may_change_things(self, session: Session):
        assert login(session, {"host": "api.example.com", "origin": "https://evil.example.com"}).status_code == 403
        assert login(session, {"host": "api.example.com", "origin": "https://api.example.com"}).status_code == 401
        assert login(session, {"host": "api.example.com"}).status_code == 401
