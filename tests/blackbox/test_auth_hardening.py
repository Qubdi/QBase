"""Port of node-reference:server/test/auth-hardening.test.ts (5 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. The two idle-session
cases need their own SESSION_IDLE_DAYS, so each lives in a class with its own `config` marker (Node built a new app
per case there); `age_session` changes last_seen_at with SQL, as Node's drizzle update did.
"""

from __future__ import annotations

import uuid

import pytest

from helpers import Session, TestUser


def actions(db) -> list[str]:
    return [r[0] for r in db.execute("select action from audit_log order by id").fetchall()]


@pytest.fixture
def user(module_session: Session) -> TestUser:
    """A person of this test's own: one that an earlier test signed out or changed is never this one."""
    email = f"user-{uuid.uuid4().hex[:8]}@example.com"
    module_session.register_user(email)
    return module_session.login_user(email)


class TestAuthHardening:
    """describe('auth hardening'): one app for the file (beforeAll), a person for each test"""

    @staticmethod
    def change_password(s: Session, user: TestUser, payload: dict):
        return s.client.post("/auth/change-password", headers=user.headers, json=payload)

    def test_refuses_a_current_password_longer_than_any_the_server_accepts_before_hashing_it(
        self, module_session, user
    ):
        res = self.change_password(
            module_session, user, {"currentPassword": "x" * 201, "newPassword": "Password-456!-long"}
        )
        assert res.status_code == 400
        assert res.json()["error"] == "invalid_request"

    def test_logs_a_wrong_current_password_as_its_own_action_not_as_a_failed_sign_in(
        self, module_session, user, db
    ):
        before = len(actions(db))
        res = self.change_password(
            module_session, user, {"currentPassword": "not-the-password", "newPassword": "Password-456!-long"}
        )
        assert res.status_code == 403
        assert actions(db)[before:] == ["user.password_check_failed"]

    def test_records_a_sign_out_and_only_when_someone_was_signed_in(self, module_session, user, db):
        s = module_session
        before = len(actions(db))
        nobody = s.client.post("/auth/logout")
        assert nobody.status_code == 200
        assert actions(db)[before:] == []

        out = s.client.post("/auth/logout", headers=user.headers)
        assert out.status_code == 200
        rows = db.execute("select action, user_id from audit_log order by id").fetchall()[before:]
        assert [r[0] for r in rows] == ["user.logout"]
        assert str(rows[0][1]) == user.id


def age_session(db, days: int) -> None:
    db.execute("update sessions set last_seen_at = now() - make_interval(days => %s)", (days,))


def me(s: Session, who: TestUser):
    return s.client.get("/auth/me", headers=who.headers)


@pytest.mark.config(SESSION_IDLE_DAYS=14)
class TestIdleSessions:
    """describe('idle sessions'), the case that sets sessionIdleDays: 14"""

    def test_ends_a_session_unused_for_longer_than_the_idle_limit_and_keeps_a_recent_one(self, session, db):
        session.register_user("idle@example.com")
        who = session.login_user("idle@example.com")
        assert me(session, who).status_code == 200
        age_session(db, 10)
        assert me(session, who).status_code == 200
        age_session(db, 15)
        assert me(session, who).status_code == 401


@pytest.mark.config(SESSION_IDLE_DAYS=0)
class TestIdleSessionsOff:
    """describe('idle sessions'), the case that sets sessionIdleDays: 0"""

    def test_0_turns_the_idle_limit_off(self, session, db):
        session.register_user("idle@example.com")
        who = session.login_user("idle@example.com")
        age_session(db, 25)
        assert me(session, who).status_code == 200
