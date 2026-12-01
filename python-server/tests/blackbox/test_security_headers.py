"""Port of node-reference:server/test/security-headers.test.ts (6 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. 'HSTS and caching' built
its app with trustProxy: true (TRUST_PROXY); the server refuses the value `true` (it trusts any X-Forwarded-For), so
the class uses TRUST_PROXY=1 (one proxy), which honours X-Forwarded-Proto the same way. The second HSTS case needs its
own app with cookieSecure: true, so it lives in a class with COOKIE_SECURE=true.
"""

from __future__ import annotations

import pytest

from helpers import Session


def expect_headers(headers) -> None:
    assert headers.get("x-content-type-options") == "nosniff"
    assert headers.get("x-frame-options") == "DENY"
    assert headers.get("referrer-policy") == "no-referrer"
    assert headers.get("content-security-policy") == "default-src 'none'; frame-ancestors 'none'"


class TestSecurityHeaders:
    """describe('security headers'): one app for the file (beforeAll)"""

    def test_sets_them_on_a_normal_response(self, module_session: Session):
        res = module_session.client.get("/auth/setup-status")
        assert res.status_code == 200
        expect_headers(res.headers)

    def test_sets_them_on_errors_too(self, module_session: Session):
        unauthorized = module_session.client.get("/diagrams")
        assert unauthorized.status_code == 401
        expect_headers(unauthorized.headers)
        missing = module_session.client.get("/no-such-route")
        assert missing.status_code == 404
        expect_headers(missing.headers)

    def test_sets_them_on_a_response_that_carries_a_session(self, module_session: Session):
        module_session.register_user("a@example.com")
        res = module_session.client.post(
            "/auth/login", json={"email": "a@example.com", "password": "Password-123!"}
        )
        assert res.status_code == 200
        expect_headers(res.headers)


@pytest.mark.config(TRUST_PROXY="1")
class TestHstsAndCaching:
    """describe('HSTS and caching'): the app built with trustProxy"""

    def test_sends_strict_transport_security_over_https_only(self, session: Session):
        https = session.client.get("/auth/setup-status", headers={"x-forwarded-proto": "https"})
        assert https.headers.get("strict-transport-security") == "max-age=63072000; includeSubDomains"
        http = session.client.get("/auth/setup-status")
        assert http.headers.get("strict-transport-security") is None

    def test_tells_caches_to_keep_no_copy_of_an_api_answer(self, session: Session):
        ok = session.client.get("/auth/setup-status")
        assert ok.headers.get("cache-control") == "no-store"
        err = session.client.get("/diagrams")
        assert err.headers.get("cache-control") == "no-store"


@pytest.mark.config(COOKIE_SECURE="true")
class TestHstsCookieForcedSecure:
    """describe('HSTS and caching'), the case that builds its own app with cookieSecure: true"""

    def test_sends_it_whenever_the_cookie_is_forced_secure(self, session: Session):
        res = session.client.get("/auth/setup-status")
        assert res.headers.get("strict-transport-security") is not None
