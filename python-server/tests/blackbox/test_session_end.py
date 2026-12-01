"""Port of node-reference:server/test/session-end.test.ts (2 cases): ending a session. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks.
Node calls the internal destroySession(db, token); here the same thing happens through POST /auth/logout with
that session's cookie, which destroys the session and lets go of the user's diagram locks in one transaction.
"""

from __future__ import annotations

import hashlib

import pytest

from helpers import Session, TestUser


class Ctx:
    s: Session
    admin: TestUser
    diagram_id: str

    def token_of(self, u: TestUser) -> str:
        return u.cookie.split("=")[1]

    def session_rows(self, db, u: TestUser) -> list:
        # sessions.id is the sha256 hex of the token
        sid = hashlib.sha256(self.token_of(u).encode()).hexdigest()
        return db.execute("select id from sessions where id = %s", (sid,)).fetchall()

    def lock_rows(self, db, u: TestUser) -> list:
        return db.execute("select diagram_id from diagram_locks where user_id = %s", (u.id,)).fetchall()

    def hold(self, db, u: TestUser) -> None:
        db.execute(
            "insert into diagram_locks (diagram_id, user_id, editor_id, expires_at) "
            "values (%s, %s, 'tab-1', now() + interval '60 seconds')",
            (self.diagram_id, u.id),
        )

    def end(self, u: TestUser):
        return self.s.client.post("/auth/logout", headers=u.headers)


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    c.s = module_session
    c.admin = module_session.register_user("admin@example.com")
    c.diagram_id = module_session.create_diagram(c.admin, "Held")
    return c


class TestEndingASession:
    """describe('ending a session')"""

    def test_removes_the_session_and_lets_go_of_the_diagrams_held(self, ctx, db):
        user = ctx.s.register_user("a@example.com")
        ctx.hold(db, user)
        res = ctx.end(user)
        assert res.status_code == 200
        assert len(ctx.session_rows(db, user)) == 0
        assert len(ctx.lock_rows(db, user)) == 0

    def test_keeps_the_session_when_the_locks_cannot_be_released_so_nothing_is_half_done(self, ctx, db):
        user = ctx.s.register_user("b@example.com")
        ctx.hold(db, user)
        db.execute(
            """
            create function refuse_lock_delete() returns trigger language plpgsql as
            $$ begin raise exception 'refused'; end $$"""
        )
        db.execute(
            """
            create trigger refuse_lock_delete before delete on diagram_locks
            for each row execute function refuse_lock_delete()"""
        )
        try:
            # Node's destroySession rejects; over HTTP the logout fails
            res = ctx.end(user)
            assert res.status_code == 500
            assert len(ctx.session_rows(db, user)) == 1
            assert len(ctx.lock_rows(db, user)) == 1
        finally:
            db.execute("drop trigger refuse_lock_delete on diagram_locks")
            db.execute("drop function refuse_lock_delete()")
