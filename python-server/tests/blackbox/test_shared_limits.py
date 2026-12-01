"""Black-box half of node-reference:server/test/shared-counters.test.ts (2 of 14 cases; the other 12 are in
tests/unit/test_shared_counters.py).

"limits that hold across two server processes": two server processes on one database, one allowance.
Node's per-user case used `createTestApp(..., userRateLimit=4)`; that allowance is not an environment setting, so the
case runs against the real one (600 a minute, USER_RATE_LIMIT in app.ts): the calls alternate between the two
processes and the first 429 must be call 601 of the pair, not 601 on each.
"""

from __future__ import annotations

import pytest

from helpers import Session

USER_RATE_LIMIT = 600


def test_counts_one_signed_in_user_over_both_against_one_allowance(session: Session, start_target):
    user = session.register_user("shared@example.com")
    with start_target.extra() as second:
        import httpx

        with httpx.Client(base_url=second.base_url, timeout=30) as other:
            first = session.client
            codes: list[int] = []
            for i in range(USER_RATE_LIMIT + 6):
                client = first if i % 2 == 0 else other
                codes.append(client.get("/auth/me", headers=user.headers).status_code)
    first_429 = codes.index(429)
    assert first_429 == USER_RATE_LIMIT
    assert all(c == 429 for c in codes[first_429:])


@pytest.mark.config(AUTH_RATE_LIMIT="3")
def test_counts_one_address_over_both_against_one_per_address_limit(session: Session, start_target):
    import httpx

    body = {"email": "nobody@example.com", "password": "Wrong-password-1!"}
    with start_target.extra(AUTH_RATE_LIMIT="3") as second:
        with httpx.Client(base_url=second.base_url, timeout=30) as other:
            clients = [session.client, other, session.client, other, session.client]
            codes = [c.post("/auth/login", json=body).status_code for c in clients]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]
