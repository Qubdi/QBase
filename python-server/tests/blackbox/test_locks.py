"""Port of node-reference:server/test/locks.test.ts (21 cases): the diagram edit lock. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks.
The diagram_locks rows Node reads and changes through drizzle (ctx.db) are read and changed with SQL through a
module-scoped psycopg connection. Node's `beforeEach` that empties diagram_locks is an autouse fixture.
Promise.all of the simultaneous-lock case is a ThreadPoolExecutor.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser


class Ctx:
    s: Session
    conn: psycopg.Connection
    a: TestUser
    b: TestUser
    viewer: TestUser
    stranger: TestUser
    id: str

    def lock(self, who: TestUser, editor_id: str, diagram: str | None = None):
        return self.s.client.post(
            f"/diagrams/{diagram or self.id}/lock", headers=who.headers, json={"editorId": editor_id}
        )

    def unlock(self, who: TestUser, editor_id: str):
        return self.s.client.delete(f"/diagrams/{self.id}/lock?editorId={editor_id}", headers=who.headers)

    def current(self, who: TestUser) -> str:
        return self.s.client.get(f"/diagrams/{self.id}", headers=who.headers).json()["updatedAt"]

    def save(self, who: TestUser, name: str, editor_id: str | None = None, extra: dict | None = None):
        payload = {
            "content": {**SAMPLE_CONTENT, "name": name},
            "baseUpdatedAt": self.current(who),
            **({"editorId": editor_id} if editor_id else {}),
            **(extra or {}),
        }
        return self.s.client.put(f"/diagrams/{self.id}", headers=who.headers, json=payload)

    def expire(self):
        self.conn.execute(
            "update diagram_locks set expires_at = %s where diagram_id = %s",
            (datetime.now(timezone.utc) - timedelta(seconds=1), self.id),
        )

    def rows(self):
        return self.conn.execute("select expires_at from diagram_locks").fetchall()


@pytest.fixture(scope="module")
def ctx(module_session: Session, database_url: str):
    c = Ctx()
    s = c.s = module_session
    with psycopg.connect(database_url, autocommit=True) as conn:
        c.conn = conn
        c.a = s.register_user("a@example.com")
        c.b = s.register_user("b@example.com")
        c.viewer = s.register_user("viewer@example.com")
        c.stranger = s.register_user("stranger@example.com")
        c.id = s.create_diagram(c.a)
        s.grant(c.b, "editor")
        s.grant(c.viewer, "viewer")
        yield c


@pytest.fixture(autouse=True)
def _empty_locks(ctx):
    ctx.conn.execute("delete from diagram_locks")


class TestDiagramEditLock:
    """describe('diagram edit lock')"""

    def test_gives_the_lock_to_the_first_editor_and_tells_the_second_who_has_it(self, ctx):
        first = ctx.lock(ctx.a, "tab-a")
        assert first.status_code == 200
        assert first.json() == {"held": True}

        second = ctx.lock(ctx.b, "tab-b")
        assert second.status_code == 200
        assert second.json() == {"held": False, "holder": "a@example.com"}

    def test_lets_the_holder_renew_its_lock_so_the_heartbeat_keeps_it(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        row1 = ctx.rows()[0]
        time.sleep(0.02)
        assert ctx.lock(ctx.a, "tab-a").json() == {"held": True}
        row2 = ctx.rows()[0]
        assert row2[0] > row1[0]

    def test_treats_a_second_tab_of_the_same_user_as_another_editor(self, ctx):
        ctx.lock(ctx.a, "tab-1")
        other = ctx.lock(ctx.a, "tab-2")
        assert other.json() == {"held": False, "holder": "a@example.com"}

    def test_sec_049_refuses_an_editor_id_that_starts_with_handoff_which_is_the_servers_own(self, ctx):
        res = ctx.lock(ctx.a, "handoff:mine")
        assert res.status_code == 400
        # nothing was locked, so another editor still gets the diagram
        assert ctx.lock(ctx.b, "tab-b").json() == {"held": True}
        # the same everywhere an editor id is taken
        save = ctx.s.client.put(
            f"/diagrams/{ctx.id}", headers=ctx.b.headers, json={"title": "x", "editorId": "handoff:mine"}
        )
        assert save.status_code == 400
        assert ctx.unlock(ctx.b, "handoff:mine").status_code == 400

    def test_frees_the_diagram_when_its_editor_lets_go(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        assert ctx.unlock(ctx.a, "tab-a").status_code == 204
        assert ctx.lock(ctx.b, "tab-b").json() == {"held": True}

    def test_does_not_let_anyone_else_release_a_lock(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        ctx.unlock(ctx.b, "tab-a")  # right editor id, wrong user
        ctx.unlock(ctx.a, "tab-2")  # right user, wrong editor
        body = ctx.lock(ctx.b, "tab-b").json()
        assert body["held"] is False

    def test_lets_someone_take_over_a_lock_nobody_renewed(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        ctx.expire()
        assert ctx.lock(ctx.b, "tab-b").json() == {"held": True}
        # and now it is a who is locked out
        assert ctx.lock(ctx.a, "tab-a").json() == {"held": False, "holder": "b@example.com"}

    def test_lets_only_one_of_two_simultaneous_requests_win(self, ctx):
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(ctx.lock, ctx.a, "tab-a")
            f2 = pool.submit(ctx.lock, ctx.b, "tab-b")
            r1, r2 = f1.result(), f2.result()
        assert sorted(r.json()["held"] for r in (r1, r2)) == [False, True]
        assert len(ctx.rows()) == 1

    def test_is_only_for_people_who_can_edit(self, ctx):
        assert ctx.lock(ctx.viewer, "tab-v").status_code == 403
        assert ctx.lock(ctx.stranger, "tab-s").status_code == 404
        signed_out = ctx.s.client.post(f"/diagrams/{ctx.id}/lock", json={"editorId": "x"})
        assert signed_out.status_code == 401
        assert len(ctx.rows()) == 0

    def test_needs_an_editor_id(self, ctx):
        res = ctx.s.client.post(f"/diagrams/{ctx.id}/lock", headers=ctx.a.headers, json={})
        assert res.status_code == 400


class TestSaving:
    """describe('saving')"""

    def test_lets_the_editor_holding_the_lock_save(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        res = ctx.save(ctx.a, "by a", "tab-a")
        assert res.status_code == 200
        assert res.json().get("content") is None
        stored = ctx.s.client.get(f"/diagrams/{ctx.id}", headers=ctx.a.headers)
        assert stored.json()["content"]["name"] == "by a"

    def test_refuses_a_save_from_someone_else_and_leaves_the_diagram_alone(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        res = ctx.save(ctx.b, "by b", "tab-b")
        assert res.status_code == 423
        body = res.json()
        assert body["error"] == "locked"
        assert body["holder"] == "a@example.com"
        assert body["message"] == "a@example.com is editing this diagram."
        stored = ctx.s.client.get(f"/diagrams/{ctx.id}", headers=ctx.a.headers)
        assert stored.json()["content"]["name"] != "by b"

    def test_refuses_a_save_from_another_tab_of_the_same_user(self, ctx):
        ctx.lock(ctx.a, "tab-1")
        assert ctx.save(ctx.a, "tab 2", "tab-2").status_code == 423
        assert ctx.save(ctx.a, "tab 1", "tab-1").status_code == 200

    def test_refuses_a_title_change_from_someone_else_too(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        res = ctx.s.client.put(
            f"/diagrams/{ctx.id}", headers=ctx.b.headers, json={"title": "renamed by b", "editorId": "tab-b"}
        )
        assert res.status_code == 423

    def test_takes_the_lock_when_nobody_has_it_so_others_are_kept_out(self, ctx):
        assert ctx.save(ctx.a, "first", "tab-a").status_code == 200
        body = ctx.lock(ctx.b, "tab-b").json()
        assert body["held"] is False
        assert body["holder"] == "a@example.com"
        assert ctx.save(ctx.b, "second", "tab-b").status_code == 423

    def test_renews_the_lock_so_a_long_editing_session_is_not_cut_off(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        ctx.expire()
        assert ctx.save(ctx.a, "late", "tab-a").status_code == 200
        assert ctx.lock(ctx.b, "tab-b").json()["held"] is False

    def test_lets_a_save_through_once_the_lock_ran_out(self, ctx):
        ctx.lock(ctx.a, "tab-a")
        ctx.expire()
        assert ctx.save(ctx.b, "took over", "tab-b").status_code == 200

    def test_treats_a_save_without_an_editor_id_as_the_users_own_api_call(self, ctx):
        assert ctx.save(ctx.a, "cli").status_code == 200
        assert ctx.save(ctx.a, "cli again").status_code == 200
        assert ctx.save(ctx.b, "other").status_code == 423

    def test_still_refuses_a_save_based_on_an_old_copy(self, ctx):
        base = ctx.current(ctx.a)
        ctx.lock(ctx.a, "tab-a")
        ctx.save(ctx.a, "newer", "tab-a")
        stale = ctx.s.client.put(
            f"/diagrams/{ctx.id}",
            headers=ctx.a.headers,
            json={
                "content": {**SAMPLE_CONTENT, "name": "old base"},
                "baseUpdatedAt": base,
                "editorId": "tab-a",
            },
        )
        assert stale.status_code == 409


class TestLifecycle:
    """the two cases after the nested describe, still inside describe('diagram edit lock')"""

    def test_goes_away_with_the_diagram(self, ctx):
        other = ctx.s.create_diagram(ctx.a, "short lived")
        assert ctx.lock(ctx.a, "tab-a", other).json() == {"held": True}
        res = ctx.s.client.delete(f"/diagrams/{other}", headers=ctx.a.headers)
        assert res.status_code == 204
        assert len(ctx.rows()) == 0

    def test_is_let_go_when_the_user_signs_out(self, ctx):
        ctx.lock(ctx.b, "tab-b")
        ctx.s.client.post("/auth/logout", headers=ctx.b.headers)
        assert len(ctx.rows()) == 0
        assert ctx.lock(ctx.a, "tab-a").json() == {"held": True}
