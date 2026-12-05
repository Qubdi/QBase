"""Port of node-reference:server/test/user-status.test.ts (17 cases): active / disabled accounts. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. The cases build on
each other in file order (as in Node), so each nested `describe`'s `beforeAll` is a class-scoped autouse fixture.
The audit_log rows Node reads through drizzle are read with SQL through the `db` fixture.
"""

from __future__ import annotations

import pytest

from helpers import Session, TestUser


class Ctx:
    s: Session
    admin: TestUser
    member: TestUser
    other: TestUser
    diagram_id: str

    def patch(self, who: TestUser, user_id: str, body: dict):
        return self.s.client.patch(f"/admin/users/{user_id}", headers=who.headers, json=body)

    def login(self, email: str, password: str = "Password-123!"):
        return self.s.client.post("/auth/login", json={"email": email, "password": password})

    def get(self, url: str, who: TestUser):
        return self.s.client.get(url, headers=who.headers)


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.admin = s.register_user("admin@example.com")
    c.member = s.register_user("member@example.com")
    c.other = s.register_user("other@example.com")
    s.grant(c.member, "editor")
    c.diagram_id = s.create_diagram(c.member, "Member diagram")
    return c


class TestUserStatus:
    """describe('user status (active / disabled)')"""

    def test_starts_every_account_as_active(self, ctx):
        res = ctx.get("/admin/users", ctx.admin)
        assert all(u["isActive"] for u in res.json()["items"])


class TestDisablingAUser:
    """describe('disabling a user')"""

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def disabled(cls, ctx):
        old_session = ctx.s.login_user("member@example.com")
        assert ctx.get("/auth/me", old_session).status_code == 200
        res = ctx.patch(ctx.admin, ctx.member.id, {"isActive": False})
        assert res.status_code == 200
        body = res.json()
        assert body["id"] == ctx.member.id
        assert body["isActive"] is False
        return old_session

    def test_ends_every_session_they_had_at_once(self, ctx, disabled):
        old_session = disabled
        assert ctx.get("/auth/me", ctx.member).status_code == 401
        assert ctx.get("/auth/me", old_session).status_code == 401
        assert ctx.get("/diagrams", old_session).status_code == 401
        assert ctx.get(f"/diagrams/{ctx.diagram_id}", old_session).status_code == 401

    def test_refuses_to_sign_them_in_with_the_same_answer_as_a_wrong_password(self, ctx):
        res = ctx.login("member@example.com")
        assert res.status_code == 401
        assert res.json()["error"] == "invalid_credentials"
        assert res.cookies.get("qbase_session") is None

    def test_still_answers_a_wrong_password_with_the_usual_error_not_the_status(self, ctx):
        res = ctx.login("member@example.com", "not-the-password")
        assert res.status_code == 401
        assert res.json()["error"] == "invalid_credentials"

    def test_shows_them_as_disabled_in_the_list_and_the_status_filter(self, ctx):
        all_ = ctx.get("/admin/users", ctx.admin).json()
        row = next(u for u in all_["items"] if u["id"] == ctx.member.id)
        assert row["isActive"] is False
        assert all_["total"] == 3

        disabled = ctx.get("/admin/users?status=disabled", ctx.admin).json()
        assert disabled["total"] == 1
        assert disabled["items"][0]["id"] == ctx.member.id

        active = ctx.get("/admin/users?status=active", ctx.admin).json()
        assert active["total"] == 2
        assert ctx.member.id not in [u["id"] for u in active["items"]]

    def test_combines_the_status_filter_with_search(self, ctx):
        hit = ctx.get("/admin/users?status=disabled&q=member", ctx.admin).json()
        assert hit["total"] == 1
        miss = ctx.get("/admin/users?status=active&q=member", ctx.admin).json()
        assert miss["total"] == 0

    def test_keeps_their_diagrams_and_project_access_intact(self, ctx):
        projects = ctx.get("/admin/projects", ctx.admin).json()["items"]
        assert projects[0]["members"] == 1
        assert projects[0]["diagrams"] == 1
        # an admin can still see the diagram
        assert ctx.get(f"/diagrams/{ctx.diagram_id}", ctx.admin).status_code == 200

    def test_rejects_an_unknown_status_filter(self, ctx):
        assert ctx.get("/admin/users?status=banned", ctx.admin).status_code == 400


class TestEnablingAUserAgain:
    """describe('enabling a user again')"""

    @pytest.fixture(scope="class", autouse=True)
    @classmethod
    def enabled(cls, ctx):
        res = ctx.patch(ctx.admin, ctx.member.id, {"isActive": True})
        assert res.status_code == 200
        assert res.json()["isActive"] is True

    def test_lets_them_sign_in_with_the_access_they_had_before(self, ctx):
        again = ctx.s.login_user("member@example.com")
        assert ctx.get("/auth/me", again).status_code == 200
        assert ctx.get(f"/diagrams/{ctx.diagram_id}", again).status_code == 200
        write = ctx.s.client.put(
            f"/diagrams/{ctx.diagram_id}", headers=again.headers, json={"title": "Renamed after re-enable"}
        )
        assert write.status_code == 200

    def test_does_not_bring_back_the_sessions_that_were_ended(self, ctx):
        assert ctx.get("/auth/me", ctx.member).status_code == 401


class TestGuardRails:
    """describe('guard rails')"""

    def test_does_not_let_admins_disable_themselves(self, ctx):
        res = ctx.patch(ctx.admin, ctx.admin.id, {"isActive": False})
        assert res.status_code == 400
        assert res.json()["error"] == "cannot_disable_self"
        assert ctx.get("/auth/me", ctx.admin).status_code == 200

    def test_does_not_let_a_non_admin_change_anyones_status(self, ctx):
        res = ctx.patch(ctx.other, ctx.member.id, {"isActive": False})
        assert res.status_code == 404
        self_ = ctx.patch(ctx.other, ctx.other.id, {"isActive": False})
        assert self_.status_code == 404

    def test_returns_404_for_an_unknown_user_and_400_for_an_empty_update(self, ctx):
        res = ctx.patch(ctx.admin, "00000000-0000-4000-8000-000000000000", {"isActive": False})
        assert res.status_code == 404
        assert ctx.patch(ctx.admin, ctx.other.id, {}).status_code == 400

    def test_counts_only_admins_who_can_still_sign_in_when_protecting_the_last_one(self, ctx):
        second = ctx.s.register_user("second-admin@example.com")
        res = ctx.patch(ctx.admin, second.id, {"isAdmin": True, "adminPassword": "Password-123!"})
        assert res.status_code == 200
        second_session = ctx.s.login_user("second-admin@example.com")

        # two active admins: one may disable the other
        off = ctx.patch(second_session, ctx.admin.id, {"isActive": False})
        assert off.status_code == 200

        # now the second admin is the only one who can sign in: they stay
        demote = ctx.patch(second_session, second.id, {"isAdmin": False})
        assert demote.status_code == 400
        assert demote.json()["error"] == "last_admin"
        self_ = ctx.patch(second_session, second.id, {"isActive": False})
        assert self_.status_code == 400

        # restore the first admin for the tests that follow
        assert ctx.patch(second_session, ctx.admin.id, {"isActive": True}).status_code == 200
        ctx.admin = ctx.s.login_user("admin@example.com")

    def test_lets_a_disabled_admin_be_demoted_since_they_could_not_sign_in_anyway(self, ctx):
        spare = ctx.s.register_user("spare-admin@example.com")
        spare_id = spare.id
        promoted = ctx.patch(ctx.admin, spare_id, {"isAdmin": True, "adminPassword": "Password-123!"})
        assert promoted.status_code == 200
        assert ctx.patch(ctx.admin, spare_id, {"isActive": False}).status_code == 200
        res = ctx.patch(ctx.admin, spare_id, {"isAdmin": False})
        assert res.status_code == 200


class TestAuditTrail:
    """describe('audit trail')"""

    def test_records_who_disabled_and_who_enabled_an_account(self, ctx, db):
        rows = db.execute("select action, user_id from audit_log order by id").fetchall()
        actions = [r[0] for r in rows]
        assert "user.disable" in actions
        assert "user.enable" in actions
        disable = next(r for r in rows if r[0] == "user.disable")
        assert str(disable[1]) == ctx.admin.id

    def test_logs_a_plain_edit_as_an_update_not_as_a_status_change(self, ctx, db):
        before = len(db.execute("select id from audit_log").fetchall())
        # already active: nothing about the status changes
        assert ctx.patch(ctx.admin, ctx.other.id, {"isActive": True}).status_code == 200
        rows = db.execute("select action from audit_log order by id").fetchall()
        assert len(rows) == before + 1
        assert rows[-1][0] == "user.update"
