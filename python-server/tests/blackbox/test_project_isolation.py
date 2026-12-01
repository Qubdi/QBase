"""Port of node-reference:server/test/project-isolation.test.ts (34 cases): isolation between projects. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks.
Access comes from a project. These tests use two projects with separate teams, so a user who can write somewhere
is never mistaken for a user who can write here: every route that names a diagram, link, report or saved
connection must refuse someone from the other project.

Settings: Node passes `{ connectionKey: KEY, secretsKey: KEY }`; here CONNECTION_KEY and SECRETS_KEY are both KEY.
The key is 32 characters here (CONNECTION_KEY/SECRETS_KEY have a 32 minimum from the environment).
Node fires some groups of requests with Promise.all; here they run one after the other (same requests, same
assertions on each answer).
"""

from __future__ import annotations

import uuid

import psycopg
import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser

# Node hands the key to the app directly (31 chars); the env var needs 32+, so the key is longer (same use)
KEY = "a-test-key-of-at-least-32-chars!"

pytestmark = pytest.mark.config(CONNECTION_KEY=KEY, SECRETS_KEY=KEY)


class Ctx:
    s: Session
    conn: psycopg.Connection
    admin: TestUser
    alice: TestUser  # editor in project A only
    bob: TestUser  # editor in project B only
    vera: TestUser  # viewer in project A, editor in project B
    project_a: str
    project_b: str
    slug_b: str
    diagram_a: str
    diagram_b: str
    link_a: str
    link_b: str
    connection_a: str
    connection_b: str
    report_b: str

    def inject(self, who: TestUser | None, method: str, url: str, payload: object | None = None):
        kwargs: dict = {"headers": who.headers} if who else {}
        if payload is not None:
            kwargs["json"] = payload
        return self.s.client.request(method, url, **kwargs)

    def make_project(self, name: str) -> dict:
        res = self.inject(self.admin, "POST", "/admin/projects", {"name": name})
        assert res.status_code == 201
        return res.json()

    def member(self, project_id: str, user: TestUser, role: str) -> None:
        res = self.inject(self.admin, "PUT", f"/admin/projects/{project_id}/members/{user.id}", {"role": role})
        assert res.status_code == 200

    def diagram_in(self, user: TestUser, project_id: str, title: str) -> str:
        res = self.inject(user, "POST", "/diagrams", {"title": title, "content": SAMPLE_CONTENT, "projectId": project_id})
        assert res.status_code == 201
        return res.json()["id"]

    def connection_in(self, user: TestUser, project_id: str, name: str) -> str:
        res = self.inject(
            user,
            "POST",
            "/introspect/connections",
            {
                "name": name,
                "projectId": project_id,
                "dialect": "postgresql",
                "host": "db.example.com",
                "database": "shop",
                "user": "reader",
                "password": f"secret-of-{name}",
            },
        )
        assert res.status_code == 201
        return res.json()["id"]

    def rows(self, sql: str, *params):
        return self.conn.execute(sql, params).fetchall()


@pytest.fixture(scope="module")
def ctx(module_session: Session, database_url: str):
    c = Ctx()
    c.s = module_session
    with psycopg.connect(database_url, autocommit=True) as conn:
        c.conn = conn
        c.admin = module_session.register_user("admin@example.com")
        c.alice = module_session.register_user("alice@example.com")
        c.bob = module_session.register_user("bob@example.com")
        c.vera = module_session.register_user("vera@example.com")
        c.project_a = c.make_project("Alpha")["id"]
        pb = c.make_project("Bravo")
        c.project_b, c.slug_b = pb["id"], pb["slug"]
        c.member(c.project_a, c.alice, "editor")
        c.member(c.project_b, c.bob, "editor")
        c.member(c.project_a, c.vera, "viewer")
        c.member(c.project_b, c.vera, "editor")

        c.diagram_a = c.diagram_in(c.alice, c.project_a, "Alpha schema")
        c.diagram_b = c.diagram_in(c.bob, c.project_b, "Bravo schema")
        # both published, so a viewer of A could read A
        for who, did in [(c.alice, c.diagram_a), (c.bob, c.diagram_b)]:
            assert c.inject(who, "POST", f"/diagrams/{did}/publish", {}).status_code == 201
        c.link_a = c.inject(c.alice, "POST", f"/diagrams/{c.diagram_a}/share-links", {}).json()["id"]
        c.link_b = c.inject(c.bob, "POST", f"/diagrams/{c.diagram_b}/share-links", {}).json()["id"]
        c.connection_a = c.connection_in(c.alice, c.project_a, "alpha-db")
        c.connection_b = c.connection_in(c.bob, c.project_b, "bravo-db")
        c.report_b = str(
            conn.execute(
                "insert into drift_reports (diagram_id, status, trigger) values (%s, 'clean', 'manual') returning id",
                (c.diagram_b,),
            ).fetchone()[0]
        )
        yield c


class TestAMemberOfAnotherProject:
    """describe('a member of another project')"""

    def test_cannot_read_list_or_find_the_other_project(self, ctx):
        assert ctx.inject(ctx.alice, "GET", f"/projects/{ctx.project_b}").status_code == 404
        assert ctx.inject(ctx.alice, "GET", f"/projects/{ctx.slug_b}").status_code == 404
        mine = ctx.inject(ctx.alice, "GET", "/projects")
        assert mine.status_code == 200
        ids = [p["id"] for p in mine.json()["items"]]
        assert ids == [ctx.project_a]

    def test_gets_an_empty_list_when_filtering_by_the_other_project(self, ctx):
        res = ctx.inject(ctx.alice, "GET", f"/diagrams?projectId={ctx.project_b}")
        assert res.status_code == 200
        assert res.json() == []
        all_ = ctx.inject(ctx.alice, "GET", "/diagrams")
        assert [d["id"] for d in all_.json()] == [ctx.diagram_a]

    def test_cannot_create_a_diagram_in_the_other_project(self, ctx):
        res = ctx.inject(
            ctx.alice, "POST", "/diagrams", {"title": "Planted", "content": SAMPLE_CONTENT, "projectId": ctx.project_b}
        )
        assert res.status_code == 404
        planted = ctx.rows("select id from diagrams where title = %s", "Planted")
        assert planted == []

    @pytest.mark.parametrize(
        "method,suffix",
        [
            ("GET", ""),
            ("GET", "/summary"),
            ("GET", "/publish-status"),
            ("GET", "/versions"),
            ("GET", "/versions/1"),
            ("GET", "/members"),
            ("GET", "/lint"),
            ("GET", "/lint?source=published"),
            ("GET", "/lint-config"),
            ("GET", "/drift"),
            ("GET", "/drift/reports"),
            ("GET", "/share-links"),
        ],
    )
    def test_gets_404_for_method_on_the_diagram_suffix(self, ctx, method, suffix):
        res = ctx.inject(ctx.alice, method, f"/diagrams/{ctx.diagram_b}{suffix}")
        assert res.status_code == 404
        # nothing of the diagram leaks into the refusal
        assert "Bravo" not in res.text

    def test_cannot_change_lock_publish_or_delete_the_diagram(self, ctx):
        before = ctx.rows("select * from diagrams where id = %s", ctx.diagram_b)
        d = ctx.diagram_b
        attempts = [
            ctx.inject(ctx.alice, "PUT", f"/diagrams/{d}", {"title": "Owned"}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/lock", {"editorId": "tab-1"}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/lock/poke", {"editorId": "tab-1"}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/publish", {}),
            ctx.inject(ctx.alice, "PUT", f"/diagrams/{d}/lint-config", {"config": {}}),
            ctx.inject(ctx.alice, "PUT", f"/diagrams/{d}/drift", {"connectionId": None}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/drift/check", {}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/drift/dismiss", {}),
            ctx.inject(ctx.alice, "DELETE", f"/diagrams/{d}"),
        ]
        for res in attempts:
            assert res.status_code == 404
        after = ctx.rows("select * from diagrams where id = %s", d)
        assert after == before
        settings = ctx.rows("select * from drift_settings where diagram_id = %s", d)
        assert settings == []

    def test_cannot_release_the_edit_lock_someone_else_holds(self, ctx):
        d = ctx.diagram_b
        taken = ctx.inject(ctx.bob, "POST", f"/diagrams/{d}/lock", {"editorId": "bob-tab"})
        assert taken.json() == {"held": True}
        # releasing answers 204 whoever asks, but only ever lets go of the caller's own lock
        release = ctx.inject(ctx.alice, "DELETE", f"/diagrams/{d}/lock?editorId=bob-tab")
        assert release.status_code == 204
        still = ctx.inject(ctx.bob, "POST", f"/diagrams/{d}/lock", {"editorId": "bob-tab"})
        assert still.json() == {"held": True}
        # and a second editor of B still finds it held by bob
        other = ctx.inject(ctx.vera, "POST", f"/diagrams/{d}/lock", {"editorId": "vera-tab"})
        assert other.json()["held"] is False
        ctx.inject(ctx.bob, "DELETE", f"/diagrams/{d}/lock?editorId=bob-tab")

    def test_cannot_read_a_drift_report_of_the_other_diagram(self, ctx):
        res = ctx.inject(ctx.alice, "GET", f"/diagrams/{ctx.diagram_b}/drift/reports/{ctx.report_b}")
        assert res.status_code == 404

    def test_cannot_manage_the_other_diagrams_share_links(self, ctx):
        d, link = ctx.diagram_b, ctx.link_b
        attempts = [
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/share-links", {}),
            ctx.inject(ctx.alice, "PATCH", f"/diagrams/{d}/share-links/{link}", {"access": "off"}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{d}/share-links/{link}/regenerate", {}),
            ctx.inject(ctx.alice, "DELETE", f"/diagrams/{d}/share-links/{link}"),
        ]
        for res in attempts:
            assert res.status_code == 404
        access, revoked_at = ctx.rows("select access, revoked_at from share_links where id = %s", link)[0]
        assert access == "anyone"
        assert revoked_at is None
        links = ctx.rows("select id from share_links where diagram_id = %s", d)
        assert len(links) == 1


class TestIdsFromAnotherDiagram:
    """describe('ids from another diagram'): the caller can write diagram A, and names B's link under A's path"""

    def test_do_not_let_a_writer_reach_another_diagrams_link_through_their_own(self, ctx):
        a, link = ctx.diagram_a, ctx.link_b
        attempts = [
            ctx.inject(ctx.alice, "PATCH", f"/diagrams/{a}/share-links/{link}", {"access": "off"}),
            ctx.inject(ctx.alice, "POST", f"/diagrams/{a}/share-links/{link}/regenerate", {}),
            ctx.inject(ctx.alice, "DELETE", f"/diagrams/{a}/share-links/{link}"),
        ]
        for res in attempts:
            assert res.status_code == 404
        access, revoked_at, diagram_id = ctx.rows(
            "select access, revoked_at, diagram_id from share_links where id = %s", link
        )[0]
        assert access == "anyone"
        assert revoked_at is None
        assert str(diagram_id) == ctx.diagram_b

    def test_do_not_let_a_writer_read_another_diagrams_drift_report_through_their_own(self, ctx):
        res = ctx.inject(ctx.alice, "GET", f"/diagrams/{ctx.diagram_a}/drift/reports/{ctx.report_b}")
        assert res.status_code == 404

    def test_do_not_let_a_diagrams_drift_check_use_another_projects_saved_connection(self, ctx):
        res = ctx.inject(ctx.alice, "PUT", f"/diagrams/{ctx.diagram_a}/drift", {"connectionId": ctx.connection_b})
        assert res.status_code == 400
        assert res.json()["error"] == "connection_not_found"
        settings = ctx.rows("select * from drift_settings where diagram_id = %s", ctx.diagram_a)
        assert settings == []

    def test_still_let_the_owner_of_the_link_manage_it_under_its_own_diagram(self, ctx):
        res = ctx.inject(ctx.alice, "PATCH", f"/diagrams/{ctx.diagram_a}/share-links/{ctx.link_a}", {"live": True})
        assert res.status_code == 200
        assert res.json()["live"] is True


class TestSavingADiagram:
    """describe('saving a diagram')"""

    def test_ignores_fields_that_would_move_it_to_another_project_or_owner(self, ctx):
        res = ctx.inject(
            ctx.alice,
            "PUT",
            f"/diagrams/{ctx.diagram_a}",
            {"title": "Alpha renamed", "projectId": ctx.project_b, "ownerId": ctx.bob.id, "id": ctx.diagram_b},
        )
        assert res.status_code == 200
        title, project_id, owner_id = ctx.rows(
            "select title, project_id, owner_id from diagrams where id = %s", ctx.diagram_a
        )[0]
        assert title == "Alpha renamed"
        assert str(project_id) == ctx.project_a
        assert str(owner_id) == ctx.alice.id
        (other_title,) = ctx.rows("select title from diagrams where id = %s", ctx.diagram_b)[0]
        assert other_title == "Bravo schema"

    def test_does_not_let_the_creator_pick_another_owner(self, ctx):
        res = ctx.inject(
            ctx.alice,
            "POST",
            "/diagrams",
            {"title": "Mine", "content": SAMPLE_CONTENT, "projectId": ctx.project_a, "ownerId": ctx.bob.id},
        )
        assert res.status_code == 201
        (owner_id,) = ctx.rows("select owner_id from diagrams where id = %s", res.json()["id"])[0]
        assert str(owner_id) == ctx.alice.id


class TestSavedConnections:
    """describe('saved connections')"""

    def test_are_not_listed_to_editors_of_another_project(self, ctx):
        res = ctx.inject(ctx.alice, "GET", f"/introspect/connections?projectId={ctx.project_b}")
        assert res.status_code == 404

    def test_cannot_be_changed_or_deleted_from_another_project(self, ctx):
        before = ctx.rows("select * from saved_connections where id = %s", ctx.connection_b)
        put = ctx.inject(
            ctx.alice,
            "PUT",
            f"/introspect/connections/{ctx.connection_b}",
            {
                "name": "hijacked",
                "dialect": "postgresql",
                "host": "attacker.example.com",
                "database": "shop",
                "user": "reader",
                "password": "x",
            },
        )
        assert put.status_code == 404
        delete = ctx.inject(ctx.alice, "DELETE", f"/introspect/connections/{ctx.connection_b}")
        assert delete.status_code == 404
        after = ctx.rows("select * from saved_connections where id = %s", ctx.connection_b)
        assert after == before

    def test_cannot_be_used_to_read_a_database_from_another_project(self, ctx):
        for url in ["/introspect", "/introspect/catalog"]:
            res = ctx.inject(ctx.alice, "POST", url, {"savedConnectionId": ctx.connection_b})
            assert res.status_code == 404
            # neither the host nor the stored password comes back
            assert "db.example.com" not in res.text
            assert "secret-of" not in res.text

    def test_cannot_be_saved_into_a_project_the_caller_does_not_belong_to(self, ctx):
        res = ctx.inject(
            ctx.alice,
            "POST",
            "/introspect/connections",
            {
                "name": "planted",
                "projectId": ctx.project_b,
                "dialect": "postgresql",
                "host": "db.example.com",
                "database": "shop",
                "user": "reader",
                "password": "x",
            },
        )
        assert res.status_code == 404

    def test_are_closed_to_a_viewer_of_their_project_even_if_they_edit_elsewhere(self, ctx):
        # vera writes in B, but only views A
        assert ctx.inject(ctx.vera, "GET", f"/introspect/connections?projectId={ctx.project_a}").status_code == 403
        use = ctx.inject(ctx.vera, "POST", "/introspect/catalog", {"savedConnectionId": ctx.connection_a})
        assert use.status_code == 404
        delete = ctx.inject(ctx.vera, "DELETE", f"/introspect/connections/{ctx.connection_a}")
        assert delete.status_code == 403
        rows = ctx.rows("select id from saved_connections where id = %s", ctx.connection_a)
        assert len(rows) == 1


class TestAUserWithDifferentRolesInTwoProjects:
    """describe('a user with different roles in two projects')"""

    def test_keeps_the_viewer_role_in_the_project_where_it_is_a_viewer(self, ctx):
        a = ctx.diagram_a
        read = ctx.inject(ctx.vera, "GET", f"/diagrams/{a}")
        assert read.status_code == 200
        assert read.json()["role"] == "viewer"
        for res in [
            ctx.inject(ctx.vera, "PUT", f"/diagrams/{a}", {"title": "Nope"}),
            ctx.inject(ctx.vera, "POST", f"/diagrams/{a}/publish", {}),
            ctx.inject(ctx.vera, "POST", f"/diagrams/{a}/share-links", {}),
            ctx.inject(ctx.vera, "GET", f"/diagrams/{a}/share-links"),
            ctx.inject(ctx.vera, "GET", f"/diagrams/{a}/members"),
            ctx.inject(ctx.vera, "GET", f"/diagrams/{a}/drift"),
            ctx.inject(ctx.vera, "PUT", f"/diagrams/{a}/lint-config", {"config": {}}),
            ctx.inject(
                ctx.vera,
                "POST",
                "/diagrams",
                {"title": "Viewer made", "content": SAMPLE_CONTENT, "projectId": ctx.project_a},
            ),
        ]:
            assert res.status_code == 403

    def test_writes_in_the_project_where_it_is_an_editor(self, ctx):
        res = ctx.inject(ctx.vera, "PUT", f"/diagrams/{ctx.diagram_b}", {"title": "Bravo by Vera"})
        assert res.status_code == 200
        ctx.inject(ctx.bob, "PUT", f"/diagrams/{ctx.diagram_b}", {"title": "Bravo schema"})


class TestLosingAccess:
    """describe('losing access')"""

    def test_takes_effect_on_the_next_request_with_the_session_still_open(self, ctx):
        carol = ctx.s.register_user("carol@example.com")
        ctx.member(ctx.project_b, carol, "editor")
        assert ctx.inject(carol, "GET", f"/diagrams/{ctx.diagram_b}").status_code == 200
        removed = ctx.inject(ctx.admin, "DELETE", f"/admin/projects/{ctx.project_b}/members/{carol.id}")
        assert removed.status_code == 204
        assert ctx.inject(carol, "GET", f"/diagrams/{ctx.diagram_b}").status_code == 404
        assert ctx.inject(carol, "PUT", f"/diagrams/{ctx.diagram_b}", {"title": "late"}).status_code == 404
        assert ctx.inject(carol, "GET", f"/diagrams/{ctx.diagram_b}/share-links").status_code == 404


class TestIdsThatDoNotExist:
    """describe('ids that do not exist')"""

    def test_answer_404_the_same_as_ids_the_caller_may_not_see(self, ctx):
        ghost = str(uuid.uuid4())
        for url in [
            f"/diagrams/{ghost}",
            f"/diagrams/{ghost}/summary",
            f"/diagrams/{ghost}/members",
            f"/diagrams/{ghost}/share-links",
            f"/diagrams/{ghost}/drift",
            f"/projects/{ghost}",
        ]:
            unseen = ctx.inject(ctx.alice, "GET", url)
            assert unseen.status_code == 404
            assert unseen.json()["error"] == "not_found"
        missing_link = ctx.inject(ctx.alice, "DELETE", f"/diagrams/{ctx.diagram_a}/share-links/{ghost}")
        assert missing_link.status_code == 404
