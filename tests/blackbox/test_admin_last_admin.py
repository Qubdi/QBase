"""Port of node-reference:server/test/admin-last-admin.test.ts (6 cases): protecting the last admin. Black-box.

Replacement: the Node case imported ADMIN_SET_LOCK from admin/routes (748201, a literal here) and held it in a
transaction while the request ran. The same is done over SQL: a connection takes pg_advisory_xact_lock(748201), the
request is sent from a thread, and it must not have answered 400 ms later; after the commit it must succeed.
Each case is a clean slate (Node: createTestApp in beforeEach/afterEach for the second group).
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from helpers import Session, wait_for_lock_waiter

ADMIN_SET_LOCK = 748_201  # node-reference:server/src/admin/routes.ts


class TestProtectingTheLastAdmin:
    def test_refuses_to_demote_the_only_admin(self, session: Session):
        only = session.register_user("sole@example.com")
        res = session.client.patch(f"/admin/users/{only.id}", headers=only.headers, json={"isAdmin": False})
        assert res.status_code == 400
        assert res.json()["error"] == "last_admin"

    def test_refuses_to_let_an_admin_delete_themselves(self, session: Session):
        only = session.register_user("sole@example.com")
        res = session.client.delete(f"/admin/users/{only.id}", headers=only.headers)
        assert res.status_code == 400
        assert res.json()["error"] == "cannot_delete_self"


@pytest.fixture
def two_admins(session: Session, database_url: str):
    a = session.register_user("a@example.com")
    b = session.register_user("b@example.com")
    res = session.client.patch(
        f"/admin/users/{b.id}", headers=a.headers, json={"isAdmin": True, "adminPassword": "Password-123!"}
    )
    assert res.status_code == 200
    with psycopg.connect(database_url, autocommit=True) as conn:

        def active_admins() -> int:
            return conn.execute("select count(*) from users where is_admin and is_active").fetchone()[0]

        yield {"s": session, "a": a, "b": b, "active_admins": active_admins, "url": database_url}


class TestTwoAdminsActingAtOnce:
    def test_never_ends_with_no_admin_when_they_demote_each_other(self, two_admins):
        s, a, b = two_admins["s"], two_admins["a"], two_admins["b"]
        with ThreadPoolExecutor(2) as pool:
            f1 = pool.submit(s.client.patch, f"/admin/users/{b.id}", headers=a.headers, json={"isAdmin": False})
            f2 = pool.submit(s.client.patch, f"/admin/users/{a.id}", headers=b.headers, json={"isAdmin": False})
            codes = [f1.result().status_code, f2.result().status_code]
        # one wins; the other is refused (or no longer an admin by then)
        assert codes.count(200) == 1
        assert two_admins["active_admins"]() == 1

    def test_never_ends_with_no_admin_when_they_delete_each_other(self, two_admins):
        s, a, b = two_admins["s"], two_admins["a"], two_admins["b"]
        with ThreadPoolExecutor(2) as pool:
            f1 = pool.submit(s.client.delete, f"/admin/users/{b.id}", headers=a.headers)
            f2 = pool.submit(s.client.delete, f"/admin/users/{a.id}", headers=b.headers)
            codes = [f1.result().status_code, f2.result().status_code]
        assert codes.count(204) == 1
        assert two_admins["active_admins"]() == 1

    @pytest.mark.parametrize("kind", ["demote", "delete"])
    def test_waits_for_the_admin_set_lock_before_a_kind(self, two_admins, kind):
        s, a, b = two_admins["s"], two_admins["a"], two_admins["b"]
        result: dict = {}

        def request():
            if kind == "demote":
                result["res"] = s.client.patch(f"/admin/users/{b.id}", headers=a.headers, json={"isAdmin": False})
            else:
                result["res"] = s.client.delete(f"/admin/users/{b.id}", headers=a.headers)

        with psycopg.connect(two_admins["url"]) as holder:
            holder.execute("select pg_advisory_xact_lock(%s)", (ADMIN_SET_LOCK,))
            thread = threading.Thread(target=request)
            thread.start()
            wait_for_lock_waiter(two_admins["url"])
            # someone else is changing the admin set: this request waits
            assert "res" not in result
            holder.commit()
        thread.join(timeout=30)
        assert result["res"].status_code < 300
        assert two_admins["active_admins"]() == 1
