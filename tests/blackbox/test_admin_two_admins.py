"""The "bulk actions by two admins at once" half of node-reference:server/test/admin-user-management.test.ts (4 of 38 cases; the other
34 are in tests/blackbox/test_admin_user_management.py). Black-box.

Node built a new app per case (beforeEach); here the function-scoped `session` resets the tables per case.
The admin-set lock is the advisory lock number ADMIN_SET_LOCK = 748_201 (node-reference:server/src/admin/routes.ts), taken from SQL.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from helpers import Session, wait_for_lock_waiter

PASSWORD = "Password-123!"
ADMIN_SET_LOCK = 748_201


@pytest.fixture
def two(session: Session, database_url: str):
    a = session.register_user("a@example.com")
    b = session.register_user("b@example.com")
    res = session.client.patch(
        f"/admin/users/{b.id}", headers=a.headers, json={"isAdmin": True, "adminPassword": PASSWORD}
    )
    assert res.status_code == 200
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": session, "a": a, "b": b, "conn": conn, "url": database_url}


def active_admins(two) -> int:
    return two["conn"].execute("select count(*) from users where is_admin and is_active").fetchone()[0]


def bulk(two, who, action: str, ids: list[str]):
    return two["s"].client.post("/admin/users/bulk", headers=who.headers, json={"action": action, "ids": ids})


@pytest.mark.parametrize("action", ["disable", "delete"])
def test_never_ends_with_no_admin_when_they_each_other(two, action):
    a, b = two["a"], two["b"]
    with ThreadPoolExecutor(2) as pool:
        f1 = pool.submit(bulk, two, a, action, [b.id])
        f2 = pool.submit(bulk, two, b, action, [a.id])
        r1, r2 = f1.result(), f2.result()
    # one wins; the other is refused, or has been signed out by then
    assert len([c for c in (r1.status_code, r2.status_code) if c == 200]) == 1
    assert active_admins(two) == 1


# The test above can pass because the loser is signed out before it starts (401), which never reaches the check. This
# one holds the admin lock so the request has passed sign-in and is waiting inside the route, changes who is an admin
# meanwhile, and so shows the check itself.
@pytest.mark.parametrize("action", ["disable", "delete"])
def test_waits_for_the_admin_set_lock_and_looks_again_at_who_is_left_before_a_bulk(two, action):
    a, b = two["a"], two["b"]
    with psycopg.connect(two["url"]) as holder, ThreadPoolExecutor(1) as pool:
        with holder.transaction():
            holder.execute("select pg_advisory_xact_lock(%s)", (ADMIN_SET_LOCK,))
            pending = pool.submit(bulk, two, a, action, [b.id])
            wait_for_lock_waiter(two["url"])
            assert not pending.done()
            # while it waits, the acting admin is the one turned off: once it runs, taking b as well would leave
            # nobody who can sign in
            holder.execute("update users set is_active = false where id = %s", (a.id,))
        res = pending.result()
    assert res.status_code == 400
    assert res.json()["error"] == "last_admin"
    row = two["conn"].execute("select is_active from users where id = %s", (b.id,)).fetchone()
    assert row is not None and row[0] is True
    assert active_admins(two) == 1
