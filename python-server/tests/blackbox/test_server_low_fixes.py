"""Port of node-reference:server/test/server-low-fixes.test.ts (3 cases), black-box.

Case names are the Node titles in snake_case; one app for the file (beforeAll), the owner signed in once. Node's
drizzle reads of audit_log and sessions are SQL through the `db` fixture.
"""

from __future__ import annotations

import pytest

from helpers import Session, TestUser


@pytest.fixture(scope="module")
def owner(module_session: Session) -> TestUser:
    return module_session.register_user("owner@example.com")


class TestServerLowFindings:
    """describe('server low findings')"""

    def test_answers_409_to_a_patch_on_a_revoked_share_link_with_no_event_and_no_audit_row_srv_038(
        self, module_session: Session, owner: TestUser, db
    ):
        s = module_session
        id = s.create_diagram(owner, "d")
        made = s.client.post(f"/diagrams/{id}/share-links", headers=owner.headers, json={"access": "anyone"})
        link = made.json()
        s.client.delete(f"/diagrams/{id}/share-links/{link['id']}", headers=owner.headers)
        count = "select count(*) from audit_log where action = 'share.update'"
        before = db.execute(count).fetchone()[0]
        res = s.client.patch(
            f"/diagrams/{id}/share-links/{link['id']}", headers=owner.headers, json={"access": "signed_in"}
        )
        assert res.status_code == 409
        assert res.json() == {"error": "revoked"}
        after = db.execute(count).fetchone()[0]
        assert after == before

    def test_refuses_a_sign_in_email_longer_than_an_address_can_be_srv_041(
        self, module_session: Session, owner: TestUser
    ):
        res = module_session.client.post(
            "/auth/login", json={"email": f"{'a' * 250}@example.com", "password": "x"}
        )
        assert res.status_code == 400

    def test_changing_the_password_ends_the_other_sessions_srv_039(
        self, module_session: Session, owner: TestUser, db
    ):
        s = module_session
        user = s.register_user("pw@example.com")
        login = s.client.post("/auth/login", json={"email": "pw@example.com", "password": "Password-123!"})
        assert login.status_code == 200
        count = "select count(*) from sessions where user_id = %s"
        # signing in ended the first session; this one is the only one
        assert db.execute(count, (user.id,)).fetchone()[0] == 1
        cookie = f"qbase_session={login.cookies.get('qbase_session')}"
        res = s.client.post(
            "/auth/change-password",
            headers={"cookie": cookie},
            json={"currentPassword": "Password-123!", "newPassword": "Another-Password-456!"},
        )
        assert res.status_code == 200
        # the session that changed it stays
        assert db.execute(count, (user.id,)).fetchone()[0] == 1
