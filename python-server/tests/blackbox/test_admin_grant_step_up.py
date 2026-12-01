"""Port of node-reference:server/test/admin-grant-step-up.test.ts (6 cases): making an administrator, the acting admin proves who
they are (SEC-037). Black-box. One app for the file; the cases share state in order, as in Node.
"""

from __future__ import annotations

import random
import string

import psycopg
import pytest

from helpers import Session, TestUser

PASSWORD = "Password-123!"


class World:
    s: Session
    root: TestUser
    member: TestUser
    conn: psycopg.Connection


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = World()
    w.s = s
    w.root = s.register_user("root@example.com")
    w.member = s.register_user("member@example.com")
    w.conn = psycopg.connect(database_url, autocommit=True)
    yield w
    w.conn.close()


def send(w, method: str, url: str, payload: dict):
    return w.s.client.request(method, url, headers=w.root.headers, json=payload)


def create(w, **extra):
    suffix = "".join(random.choices(string.ascii_lowercase + string.digits, k=8))
    return send(w, "POST", "/admin/users", {"email": f"new-{suffix}@example.com", "password": "A-long-temporary-1!", **extra})


def patch(w, user_id: str, body: dict):
    return send(w, "PATCH", f"/admin/users/{user_id}", body)


def admin_flag(w, user_id: str) -> bool:
    return w.conn.execute("select is_admin from users where id = %s", (user_id,)).fetchone()[0]


def user_count(w) -> int:
    return w.conn.execute("select count(*) from users").fetchone()[0]


class TestCreatingAnAccount:
    # people are made at QAuth and appear here at their first sign-in, so there is no administrator to create here
    # with or without proof; promoting (below) is the way
    def test_is_not_done_here_qauth_makes_people_with_or_without_proof_and_nothing_is_created(self, w):
        before = user_count(w)
        for extra in ({}, {"isAdmin": False}, {"isAdmin": True}, {"isAdmin": True, "adminPassword": PASSWORD}):
            res = create(w, **extra)
            assert res.status_code == 409
            assert res.json() == {"error": "managed_by_qauth"}
        assert user_count(w) == before


class TestPromotingAnAccount:
    def test_refuses_with_no_proof_and_leaves_the_account_as_it_was(self, w):
        res = patch(w, w.member.id, {"isAdmin": True})
        assert res.status_code == 403
        assert res.json() == {"error": "step_up_required"}
        assert admin_flag(w, w.member.id) is False

    def test_refuses_a_wrong_password_and_leaves_the_account_as_it_was(self, w):
        res = patch(w, w.member.id, {"isAdmin": True, "adminPassword": "not-it"})
        assert res.status_code == 403
        assert res.json() == {"error": "wrong_password"}
        assert admin_flag(w, w.member.id) is False

    def test_promotes_with_the_acting_admins_own_password(self, w):
        res = patch(w, w.member.id, {"isAdmin": True, "adminPassword": PASSWORD})
        assert res.status_code == 200
        assert admin_flag(w, w.member.id) is True

    def test_needs_no_proof_to_take_admin_rights_away_nor_for_other_changes(self, w):
        assert patch(w, w.member.id, {"isActive": False}).status_code == 200
        assert patch(w, w.member.id, {"isActive": True}).status_code == 200
        assert patch(w, w.member.id, {"isAdmin": False}).status_code == 200
        assert admin_flag(w, w.member.id) is False

    def test_asks_only_once_when_a_request_both_promotes_and_resets_the_password_of_an_admin(self, w):
        count = "select count(*) from audit_log where action = 'user.password_check_failed'"
        before = w.conn.execute(count).fetchone()[0]
        # the target is an admin, so both the promotion and the reset want proof
        patch(w, w.member.id, {"isAdmin": True, "adminPassword": PASSWORD})
        res = patch(
            w, w.member.id, {"isAdmin": True, "password": "A-brand-new-pass-1!", "adminPassword": "not-it"}
        )
        assert res.status_code == 403
        after = w.conn.execute(count).fetchone()[0]
        assert after - before == 1
