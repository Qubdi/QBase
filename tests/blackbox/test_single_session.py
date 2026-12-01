"""Port of node-reference:server/test/single-session.test.ts (7 cases): one live session per user. Black-box.

Case names are the Node titles in snake_case. Node reads the sessions and diagram_locks tables through drizzle;
here the `db` fixture reads them with SQL.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from helpers import Session, TestUser


class Ctx:
    s: Session
    user: TestUser
    other: TestUser

    def me(self, who: TestUser):
        return self.s.client.get("/auth/me", headers=who.headers)


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    s.register_user("admin@example.com")
    c.user = s.register_user("user@example.com")
    c.other = s.register_user("other@example.com")
    s.register_user("editor@example.com")
    return c


class TestOneLiveSessionPerUser:
    """describe('one live session per user')"""

    def test_ends_the_older_session_when_the_same_account_signs_in_again(self, ctx):
        first = ctx.s.login_user("user@example.com")
        assert ctx.me(first).status_code == 200

        second = ctx.s.login_user("user@example.com")
        assert ctx.me(first).status_code == 401
        assert ctx.me(second).status_code == 200

    def test_keeps_exactly_one_session_row_for_the_account(self, ctx, db):
        ctx.s.login_user("user@example.com")
        ctx.s.login_user("user@example.com")
        rows = db.execute("select * from sessions where user_id = %s", (ctx.user.id,)).fetchall()
        assert len(rows) == 1

    def test_leaves_one_session_when_the_account_signs_in_twice_at_once(self, ctx, db):
        with ThreadPoolExecutor(max_workers=3) as pool:
            settled = list(pool.map(lambda _: ctx.s.login_user("user@example.com"), range(3)))
        rows = db.execute("select * from sessions where user_id = %s", (ctx.user.id,)).fetchall()
        assert len(rows) == 1
        live = [ctx.me(s) for s in settled]
        assert len([r for r in live if r.status_code == 200]) == 1

    def test_does_not_touch_the_sessions_of_other_accounts(self, ctx):
        ctx.s.login_user("user@example.com")
        assert ctx.me(ctx.other).status_code == 200

    def test_is_not_ended_by_someone_who_fails_to_sign_in(self, ctx):
        live = ctx.s.login_user("user@example.com")
        bad = ctx.s.client.post(
            "/auth/login", json={"email": "user@example.com", "password": "not-the-password"}
        )
        assert bad.status_code == 401
        assert ctx.me(live).status_code == 200

    def test_lets_the_account_sign_in_again_after_signing_out(self, ctx):
        first = ctx.s.login_user("user@example.com")
        ctx.s.client.post("/auth/logout", headers=first.headers)
        again = ctx.s.login_user("user@example.com")
        assert ctx.me(again).status_code == 200

    def test_lets_go_of_the_diagrams_the_old_session_was_editing(self, ctx, db):
        old = ctx.s.login_user("editor@example.com")
        diagram_id = ctx.s.create_diagram(old)
        ctx.s.client.post(f"/diagrams/{diagram_id}/lock", headers=old.headers, json={"editorId": "old-tab"})
        assert len(db.execute("select * from diagram_locks").fetchall()) == 1

        fresh = ctx.s.login_user("editor@example.com")
        assert len(db.execute("select * from diagram_locks").fetchall()) == 0
        # the new session can edit straight away, without waiting for a timeout
        lock = ctx.s.client.post(
            f"/diagrams/{diagram_id}/lock", headers=fresh.headers, json={"editorId": "new-tab"}
        )
        assert lock.json() == {"held": True}
