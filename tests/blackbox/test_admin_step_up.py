"""Port of node-reference:server/test/admin-step-up.test.ts (7 cases): promoting an account, the acting admin proves who they are.
Black-box.

Config: AUTH_MAX_FAILURES=4 for the whole file (a small lockout so the shared counter can be reached). Node ran the
second group on a fresh app with default settings; here the same server serves both groups, so the second group starts
from a clean database (and clean counters) itself and its one wrong code stays far below 4 failures.
"""

from __future__ import annotations

import dataclasses

import psycopg
import pytest

from helpers import Session, TestUser

pytestmark = pytest.mark.config(AUTH_MAX_FAILURES="4")

PASSWORD = "Password-123!"
CODE = "246810"

TRUNCATE = (
    "truncate table audit_log, sessions, project_members, projects, diagrams, saved_connections, "
    "drift_settings, drift_reports, users restart identity cascade"
)


@pytest.fixture(scope="module")
def conn(database_url: str):
    with psycopg.connect(database_url, autocommit=True) as c:
        yield c


def is_admin(conn, user_id: str) -> bool:
    return conn.execute("select is_admin from users where id = %s", (user_id,)).fetchone()[0]


class TestThePassword:
    @pytest.fixture(scope="class")
    @classmethod
    def w(cls, module_session: Session, conn):
        s = module_session
        root = s.register_user("root@example.com")
        member = s.register_user("member@example.com")
        return {"s": s, "root": root, "member": member}

    def promote(self, w, extra: dict | None = None):
        return w["s"].client.patch(
            f"/admin/users/{w['member'].id}", headers=w["root"].headers, json={"isAdmin": True, **(extra or {})}
        )

    def test_is_asked_for_and_nothing_changes_without_it(self, w, conn):
        res = self.promote(w)
        assert res.status_code == 403
        assert res.json()["error"] == "step_up_required"
        assert is_admin(conn, w["member"].id) is False

    def test_refuses_a_wrong_password_records_it_and_changes_nothing(self, w, conn):
        res = self.promote(w, {"adminPassword": "not-the-password"})
        assert res.status_code == 403
        assert res.json()["error"] == "wrong_password"
        assert is_admin(conn, w["member"].id) is False
        rows = conn.execute("select user_id from audit_log where action = 'user.password_check_failed'").fetchall()
        assert any(str(r[0]) == w["root"].id for r in rows)

    def test_goes_through_with_the_acting_admins_own_password(self, w, conn):
        res = self.promote(w, {"adminPassword": PASSWORD})
        assert res.status_code == 200
        assert is_admin(conn, w["member"].id) is True
        conn.execute("update users set is_admin = false where id = %s", (w["member"].id,))

    def test_counts_wrong_passwords_against_a_lockout(self, w):
        # a right password cleared the count; four wrong ones (AUTH_MAX_FAILURES) lock it
        for _ in range(4):
            self.promote(w, {"adminPassword": "nope"})
        locked = self.promote(w, {"adminPassword": PASSWORD})
        assert locked.status_code == 429


class TestWithASecondStepAtQauthForTheActingAdmin:
    @pytest.fixture(scope="class")
    @classmethod
    def w(cls, module_session: Session, conn):
        # a clean slate and counters, so the lockout above does not carry over (Node: a fresh app)
        s0 = module_session
        s0.fake.reset()
        conn.execute(TRUNCATE)
        conn.execute("delete from rate_counters")
        s = dataclasses.replace(s0, admin_cookie=None, admin_email=None, project_id=None, extra={})
        s.register_user("first@example.com")  # the administrator
        target = s.register_user("target@example.com")
        # the acting admin has a second step at QAuth: sign-in needs the code
        s.fake.add_person("acting@example.com", PASSWORD, mfaCode=CODE)
        first = s.client.post("/auth/login", json={"email": "acting@example.com", "password": PASSWORD})
        done = s.client.post("/auth/login/mfa", json={"challenge": first.json()["challenge"], "code": CODE})
        assert done.status_code == 200
        token = done.cookies.get("qbase_session")
        acting = TestUser(id=done.json()["id"], email="acting@example.com", cookie=f"qbase_session={token}")
        conn.execute("update users set is_admin = true where id = %s", (acting.id,))
        return {"s": s, "acting": acting, "target": target}

    def promote_target(self, w, extra: dict):
        return w["s"].client.patch(
            f"/admin/users/{w['target'].id}", headers=w["acting"].headers, json={"isAdmin": True, **extra}
        )

    def test_also_asks_for_a_code(self, w):
        res = self.promote_target(w, {"adminPassword": PASSWORD})
        assert res.status_code == 403
        assert res.json()["error"] == "mfa_code_required"

    def test_refuses_a_wrong_code(self, w):
        res = self.promote_target(w, {"adminPassword": PASSWORD, "adminCode": "000000"})
        assert res.status_code == 403
        assert res.json()["error"] == "invalid_code"

    def test_accepts_the_code(self, w):
        res = self.promote_target(w, {"adminPassword": PASSWORD, "adminCode": CODE})
        assert res.status_code == 200
