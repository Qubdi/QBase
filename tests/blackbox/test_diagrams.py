"""Port of node-reference:server/test/diagrams.test.ts (28 cases): diagram CRUD, permissions, body limits, base-checked saves,
publish status. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks.

Settings: Node's `createTestApp()` for the first, third and fourth blocks used the defaults; the second block passed
bodyLimit 2 KB and diagramBodyLimit 64 KB. One settings group for the whole file keeps the target from restarting:
BODY_LIMIT_KB=2 (as Node) and DIAGRAM_BODY_LIMIT_MB=1. The diagram limit has a 1 MB minimum, so in the case that
checks the diagram routes take more than the ordinary limit, the over-limit body is 1100 KB, not Node's 100 KB (it is
over 1 MB as 100 KB was over 64 KB); the accepted 8 KB body is unchanged. The other blocks send only small bodies,
so the 2 KB ordinary limit does not touch them.

Node made a fresh app (empty database, first person to sign in is the administrator) per `describe`; each class
here resets the database and the session's admin/project the same way before its first test (class fixture).

Replacements: the audit rows come from SQL (`select ... from audit_log`, ordered by id) instead of drizzle; passing
the edit lock on is `delete from diagram_locks`, as in Node.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import pytest

from conftest import TRUNCATE
from helpers import SAMPLE_CONTENT, Session, TestUser

pytestmark = pytest.mark.config(BODY_LIMIT_KB=2, DIAGRAM_BODY_LIMIT_MB=1)

NIL = "00000000-0000-4000-8000-000000000000"


def fresh(s: Session, database_url: str) -> None:
    """A new app: nothing registered, no admin, no project (Node's createTestApp)."""
    import psycopg

    s.fake.reset()
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(TRUNCATE)
        conn.execute("delete from rate_counters")
        conn.execute("delete from live_viewers")
    s.admin_cookie = None
    s.admin_email = None
    s.project_id = None


def get(s: Session, url: str, who: TestUser | None = None):
    return s.client.get(url, headers=who.headers if who else None)


def publish(s: Session, who: TestUser, diagram_id: str):
    return s.client.post(f"/diagrams/{diagram_id}/publish", headers=who.headers, json={})


class Ctx:
    s: Session
    owner: TestUser
    editor: TestUser
    viewer: TestUser
    stranger: TestUser
    diagram_id: str


@pytest.fixture(scope="class")
def main(module_session: Session, database_url: str) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    fresh(s, database_url)
    c.owner = s.register_user("owner@example.com")
    c.editor = s.register_user("editor@example.com")
    c.viewer = s.register_user("viewer@example.com")
    c.stranger = s.register_user("stranger@example.com")
    c.diagram_id = s.create_diagram(c.owner)
    # viewers are shown published diagrams only
    publish(s, c.owner, c.diagram_id)
    for u, role in [(c.editor, "editor"), (c.viewer, "viewer")]:
        s.grant(u, role)
    return c


class TestDiagramsAndPermissions:
    """describe('diagrams and permissions')"""

    def test_requires_login_for_every_diagram_endpoint(self, main):
        for method, url in [
            ("GET", "/diagrams"),
            ("POST", "/diagrams"),
            ("GET", f"/diagrams/{main.diagram_id}"),
            ("PUT", f"/diagrams/{main.diagram_id}"),
            ("DELETE", f"/diagrams/{main.diagram_id}"),
        ]:
            res = main.s.client.request(method, url, json={})
            assert res.status_code == 401, f"{method} {url}"

    def test_creates_a_diagram_in_a_project_an_admin_creator_is_the_owner(self, main):
        res = main.s.client.post(
            "/diagrams",
            headers=main.owner.headers,
            json={"title": "Another", "content": SAMPLE_CONTENT, "projectId": main.s.project_for()},
        )
        assert res.status_code == 201
        assert res.json()["role"] == "owner"
        assert res.json()["content"] == SAMPLE_CONTENT

    def test_validates_the_create_body(self, main):
        res = main.s.client.post("/diagrams", headers=main.owner.headers, json={"title": "", "content": {}})
        assert res.status_code == 400

    def test_rejects_content_whose_collections_or_scalars_have_the_wrong_type(self, main):
        project = main.s.project_for()
        for content in [
            {"tables": "not-a-list"},
            {"relationships": {"a": 1}},
            {"name": 42},
            {"databaseType": ["postgresql"]},
        ]:
            res = main.s.client.post(
                "/diagrams",
                headers=main.owner.headers,
                json={"title": "Bad", "content": content, "projectId": project},
            )
            assert res.status_code == 400
        res = main.s.client.put(
            f"/diagrams/{main.diagram_id}", headers=main.owner.headers, json={"content": {"tables": "nope"}}
        )
        assert res.status_code == 400

    def test_keeps_unknown_keys_in_the_content(self, main):
        project = main.s.project_for()
        res = main.s.client.post(
            "/diagrams",
            headers=main.owner.headers,
            json={
                "title": "Extra",
                "content": {**SAMPLE_CONTENT, "somethingNew": {"a": 1}},
                "projectId": project,
            },
        )
        assert res.status_code == 201
        assert res.json()["content"]["somethingNew"] == {"a": 1}

    def test_lets_every_member_read_with_their_role(self, main):
        for u, role in [(main.owner, "owner"), (main.editor, "editor"), (main.viewer, "viewer")]:
            res = get(main.s, f"/diagrams/{main.diagram_id}", u)
            assert res.status_code == 200
            assert res.json()["role"] == role

    def test_hides_the_diagram_from_strangers_with_404_on_every_method(self, main):
        for method, payload in [("GET", None), ("PUT", {"title": "hack"}), ("DELETE", None)]:
            res = main.s.client.request(
                method, f"/diagrams/{main.diagram_id}", headers=main.stranger.headers, json=payload
            )
            assert res.status_code == 404, method

    def test_returns_404_for_unknown_ids_and_400_for_malformed_ids(self, main):
        unknown = get(main.s, f"/diagrams/{NIL}", main.owner)
        assert unknown.status_code == 404
        bad = get(main.s, "/diagrams/not-a-uuid", main.owner)
        assert bad.status_code == 400

    def test_lists_only_diagrams_in_projects_the_user_belongs_to(self, main):
        mine = get(main.s, "/diagrams", main.viewer)
        # the whole project is visible to its members
        assert main.diagram_id in [d["id"] for d in mine.json()]
        none = get(main.s, "/diagrams", main.stranger)
        assert none.json() == []

    def test_stops_a_viewer_from_editing_or_deleting(self, main):
        put = main.s.client.put(f"/diagrams/{main.diagram_id}", headers=main.viewer.headers, json={"title": "nope"})
        assert put.status_code == 403
        delete = main.s.client.delete(f"/diagrams/{main.diagram_id}", headers=main.viewer.headers)
        assert delete.status_code == 403
        check = get(main.s, f"/diagrams/{main.diagram_id}", main.owner)
        assert check.json()["title"] == "My diagram"

    def test_lets_an_editor_update_but_not_delete(self, main):
        put = main.s.client.put(
            f"/diagrams/{main.diagram_id}",
            headers=main.editor.headers,
            json=main.s.with_base(
                main.editor,
                main.diagram_id,
                {"title": "Edited", "content": {**SAMPLE_CONTENT, "name": "X"}},
            ),
        )
        assert put.status_code == 200
        assert put.json()["title"] == "Edited"
        # the reply leaves the content out: the editor just sent it
        assert put.json().get("content") is None
        after = get(main.s, f"/diagrams/{main.diagram_id}", main.editor)
        assert after.json()["content"]["name"] == "X"
        delete = main.s.client.delete(f"/diagrams/{main.diagram_id}", headers=main.editor.headers)
        assert delete.status_code == 403

    def test_rejects_an_empty_update(self, main):
        res = main.s.client.put(f"/diagrams/{main.diagram_id}", headers=main.owner.headers, json={})
        assert res.status_code == 400

    def test_lets_the_owner_delete_after_which_nobody_can_read_it(self, main):
        id_ = main.s.create_diagram(main.owner, "Temp")
        delete = main.s.client.delete(f"/diagrams/{id_}", headers=main.owner.headers)
        assert delete.status_code == 204
        assert get(main.s, f"/diagrams/{id_}", main.owner).status_code == 404

    def test_audits_create_update_and_delete(self, main, db):
        id_ = main.s.create_diagram(main.owner, "Audited")
        main.s.client.put(f"/diagrams/{id_}", headers=main.owner.headers, json={"title": "Audited 2"})
        main.s.client.delete(f"/diagrams/{id_}", headers=main.owner.headers)
        rows = db.execute(
            "select action, user_id from audit_log where diagram_id = %s order by id", (id_,)
        ).fetchall()
        assert [r[0] for r in rows] == ["diagram.create", "diagram.update", "diagram.delete"]
        assert all(str(r[1]) == main.owner.id for r in rows)

    def test_hides_a_diagram_with_nothing_published_from_viewers_no_title_no_edit_time(self, main):
        s = main.s
        id_ = s.create_diagram(main.owner, "Secret working title")
        lst = get(s, "/diagrams", main.viewer).json()
        assert any(d["id"] == id_ for d in lst) is False
        summary = get(s, f"/diagrams/{id_}/summary", main.viewer)
        assert summary.status_code == 404
        assert summary.json() == {"error": "not_published"}
        got = get(s, f"/diagrams/{id_}", main.viewer)
        assert got.status_code == 404
        assert got.json() == {"error": "not_published"}
        assert "Secret working title" not in got.text
        # once published, the viewer sees it, under the published title
        publish(s, main.owner, id_)
        after = get(s, "/diagrams", main.viewer).json()
        assert any(d["id"] == id_ for d in after) is True
        assert get(s, f"/diagrams/{id_}", main.viewer).status_code == 200

    def test_summarises_one_diagram_without_its_content_exactly_as_the_list_shows_it(self, main):
        s = main.s
        id_ = s.create_diagram(main.owner, "Summarised")
        # a viewer is shown published diagrams only
        publish(s, main.owner, id_)
        for who in [main.owner, main.editor, main.viewer]:
            lst = get(s, "/diagrams", who).json()
            res = get(s, f"/diagrams/{id_}/summary", who)
            row = next((d for d in lst if d["id"] == id_), None)
            assert res.status_code == 200, who.email
            assert res.json() == row
            assert "content" not in res.json()

    def test_keeps_an_unpublished_rename_from_a_viewer_in_the_summary_too(self, main):
        s = main.s
        id_ = s.create_diagram(main.owner, "Before the rename")
        publish(s, main.owner, id_)
        s.client.put(
            f"/diagrams/{id_}",
            headers=main.owner.headers,
            json=s.with_base(main.owner, id_, {"title": "After the rename"}),
        )
        as_editor = get(s, f"/diagrams/{id_}/summary", main.editor).json()
        as_viewer = get(s, f"/diagrams/{id_}/summary", main.viewer).json()
        assert as_editor["title"] == "After the rename"
        assert as_viewer["title"] == "Before the rename"

    def test_answers_404_to_a_summary_for_a_stranger_a_missing_diagram_and_a_bad_id(self, main):
        s = main.s
        id_ = s.create_diagram(main.owner, "Private")
        assert get(s, f"/diagrams/{id_}/summary", main.stranger).status_code == 404
        assert get(s, f"/diagrams/{NIL}/summary", main.owner).status_code == 404
        assert get(s, "/diagrams/not-a-uuid/summary", main.owner).status_code == 400
        assert get(s, f"/diagrams/{id_}/summary").status_code == 401

    def test_lists_newest_first_and_pages_in_the_database_for_admins_and_members_alike(self, main):
        s = main.s
        s.create_diagram(main.owner)
        s.create_diagram(main.owner)
        for who in [main.owner, main.editor]:

            def lst(qs: str = "", who=who):
                return get(s, f"/diagrams{qs}", who).json()

            all_ = lst()
            assert len(all_) >= 3
            from datetime import datetime

            times = [datetime.fromisoformat(d["updatedAt"].replace("Z", "+00:00")).timestamp() for d in all_]
            assert times == sorted(times, reverse=True)
            assert [d["id"] for d in lst("?limit=2")] == [d["id"] for d in all_[:2]]
            assert [d["id"] for d in lst("?limit=2&offset=1")] == [d["id"] for d in all_[1:3]]
            assert lst(f"?offset={len(all_)}") == []
            assert [d["id"] for d in lst("?offset=1")] == [d["id"] for d in all_[1:]]


class TestRequestBodyLimits:
    """describe('request body limits')"""

    @staticmethod
    def big(kb: int) -> str:
        return "x" * (kb * 1024)

    @pytest.fixture(scope="class")
    @staticmethod
    def app(module_session: Session, database_url: str) -> Session:
        fresh(module_session, database_url)
        return module_session

    def test_refuses_a_large_body_on_ordinary_routes(self, app):
        res = app.client.post("/auth/login", json={"email": "a@example.com", "password": self.big(4)})
        assert res.status_code == 413

    def test_lets_the_diagram_routes_take_a_body_past_the_ordinary_limit(self, app):
        owner = app.register_user("o@example.com")
        project = app.project_for()
        ok = app.client.post(
            "/diagrams",
            headers=owner.headers,
            json={"title": "Large", "content": {**SAMPLE_CONTENT, "note": self.big(8)}, "projectId": project},
        )
        assert ok.status_code == 201
        # 1100 KB, not Node's 100 KB: the diagram limit cannot go below 1 MB through the environment
        too_big = app.client.post(
            "/diagrams",
            headers=owner.headers,
            json={"title": "Huge", "content": {**SAMPLE_CONTENT, "note": self.big(1100)}, "projectId": project},
        )
        assert too_big.status_code == 413


class TestSavingContentOnTopOfAnotherSave:
    """describe('saving content on top of another save')"""

    @pytest.fixture(scope="class")
    @staticmethod
    def env(module_session: Session, database_url: str) -> Ctx:
        c = Ctx()
        s = c.s = module_session
        fresh(s, database_url)
        c.a = s.register_user("a@example.com")  # type: ignore[attr-defined]
        c.b = s.register_user("b@example.com")  # type: ignore[attr-defined]
        c.diagram_id = s.create_diagram(c.a)  # type: ignore[attr-defined]
        s.grant(c.b, "editor")  # type: ignore[attr-defined]
        return c

    @staticmethod
    def save(env, who: TestUser, content: dict, base_updated_at=...):
        payload: dict = {"content": content}
        if base_updated_at is not ...:
            payload["baseUpdatedAt"] = base_updated_at
        return env.s.client.put(f"/diagrams/{env.diagram_id}", headers=who.headers, json=payload)

    @staticmethod
    def current(env, who: TestUser) -> str:
        return get(env.s, f"/diagrams/{env.diagram_id}", who).json()["updatedAt"]

    @staticmethod
    def pass_the_lock(db) -> None:
        # the edit lock moving from one editor to the next, as when the first closes the diagram
        db.execute("delete from diagram_locks")

    def test_needs_the_base_when_content_is_saved(self, env):
        res = self.save(env, env.a, {**SAMPLE_CONTENT, "name": "no base"})
        assert res.status_code == 400

    def test_accepts_a_save_based_on_the_current_copy_and_hands_back_the_new_updated_at(self, env):
        base = self.current(env, env.a)
        res = self.save(env, env.a, {**SAMPLE_CONTENT, "name": "one"}, base)
        assert res.status_code == 200
        assert res.json().get("content") is None
        assert res.json()["updatedAt"] != base
        assert self.current(env, env.a) == res.json()["updatedAt"]

    def test_refuses_a_save_based_on_an_older_copy_and_leaves_the_newer_one_alone(self, env, db):
        base = self.current(env, env.a)
        self.pass_the_lock(db)
        # b saves first, from the same starting point
        assert self.save(env, env.b, {**SAMPLE_CONTENT, "name": "from b"}, base).status_code == 200
        # a still holds the old copy
        self.pass_the_lock(db)
        stale = self.save(env, env.a, {**SAMPLE_CONTENT, "name": "from a"}, base)
        assert stale.status_code == 409
        assert stale.json()["error"] == "conflict"
        assert stale.json()["updatedAt"] == self.current(env, env.a)
        stored = get(env.s, f"/diagrams/{env.diagram_id}", env.a)
        assert stored.json()["content"]["name"] == "from b"

    def test_lets_the_loser_overwrite_on_purpose_by_saving_on_top_of_the_latest_copy(self, env, db):
        self.pass_the_lock(db)
        res = self.save(env, env.a, {**SAMPLE_CONTENT, "name": "a again"}, self.current(env, env.a))
        assert res.status_code == 200
        assert res.json().get("content") is None
        stored = get(env.s, f"/diagrams/{env.diagram_id}", env.a)
        assert stored.json()["content"]["name"] == "a again"

    def test_lets_only_one_of_two_simultaneous_saves_from_the_same_copy_win(self, env):
        base = self.current(env, env.a)
        # one editor, so the lock lets both in and only the base check decides
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(self.save, env, env.a, {**SAMPLE_CONTENT, "name": "race 1"}, base)
            f2 = pool.submit(self.save, env, env.a, {**SAMPLE_CONTENT, "name": "race 2"}, base)
            r1, r2 = f1.result(), f2.result()
        assert sorted([r1.status_code, r2.status_code]) == [200, 409]

    def test_does_not_ask_for_a_base_when_only_the_title_changes(self, env):
        res = env.s.client.put(f"/diagrams/{env.diagram_id}", headers=env.a.headers, json={"title": "renamed"})
        assert res.status_code == 200


class TestPublishStatus:
    """describe('publish status')"""

    def test_answers_for_people_who_can_edit_without_sending_the_content_and_refuses_viewers(
        self, module_session, database_url
    ):
        s = module_session
        fresh(s, database_url)
        owner = s.register_user("owner@example.com")
        viewer = s.register_user("viewer@example.com")
        id_ = s.create_diagram(owner)
        s.grant(viewer, "viewer")
        before = get(s, f"/diagrams/{id_}/publish-status", owner)
        assert before.status_code == 200
        assert before.json()["publishedVersion"] is None
        assert before.json()["unpublishedChanges"] is True
        assert "content" not in before.json()
        publish(s, owner, id_)
        after = get(s, f"/diagrams/{id_}/publish-status", owner)
        assert after.json()["publishedVersion"] == 1
        assert after.json()["unpublishedChanges"] is False
        assert get(s, f"/diagrams/{id_}/publish-status", viewer).status_code == 403
        assert get(s, f"/diagrams/{id_}/publish-status").status_code == 401
