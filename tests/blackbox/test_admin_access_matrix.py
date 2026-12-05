"""Port of node-reference:server/test/admin-access-matrix.test.ts (8 cases): the admin API, route by route. Black-box.

The route list is the Node one (the note in the manifest: POST /admin/users/:id/mfa/reset is gone and was never in the
list of this file). One app for the file (beforeAll -> module_session); the snapshot Node took with drizzle is read
with SQL.
"""

from __future__ import annotations

import uuid

import psycopg
import pytest

from helpers import Session, TestUser


class World:
    s: Session
    admin: TestUser
    editor: TestUser
    viewer: TestUser
    loner: TestUser
    project_id: str
    diagram_id: str
    link_id: str
    conn: psycopg.Connection


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = World()
    w.s = s
    w.admin = s.register_user("admin@example.com")
    w.editor = s.register_user("editor@example.com")
    w.viewer = s.register_user("viewer@example.com")
    w.loner = s.register_user("loner@example.com")
    w.project_id = s.project_for()
    w.diagram_id = s.create_diagram(w.editor)
    s.grant(w.viewer, "viewer")
    w.link_id = s.client.post(f"/diagrams/{w.diagram_id}/share-links", headers=w.editor.headers, json={}).json()["id"]
    w.conn = psycopg.connect(database_url, autocommit=True)
    yield w
    w.conn.close()


def routes(user: str, project: str, diagram: str, link: str) -> list[tuple[str, str, dict | None]]:
    """Every route under /admin, with a body that would do something if it were let through."""
    return [
        ("GET", "/admin/stats", None),
        ("GET", "/admin/audit", None),
        ("GET", "/admin/audit/export", None),
        ("GET", "/admin/users", None),
        ("POST", "/admin/users", {"email": "planted@example.com", "password": "Password-123!"}),
        ("PATCH", f"/admin/users/{user}", {"isAdmin": True}),
        ("DELETE", f"/admin/users/{user}", None),
        ("POST", "/admin/users/bulk", {"action": "disable", "ids": [user]}),
        ("GET", f"/admin/users/{user}/sessions", None),
        ("DELETE", f"/admin/users/{user}/sessions", None),
        ("GET", "/admin/diagrams", None),
        ("GET", f"/admin/diagrams/{diagram}/share-links", None),
        ("DELETE", f"/admin/diagrams/{diagram}/share-links/{link}", None),
        ("GET", "/admin/projects", None),
        ("POST", "/admin/projects", {"name": "Planted"}),
        ("PATCH", f"/admin/projects/{project}", {"name": "Renamed"}),
        ("DELETE", f"/admin/projects/{project}", None),
        ("GET", f"/admin/projects/{project}/members", None),
        ("PUT", f"/admin/projects/{project}/members/{user}", {"role": "editor"}),
        ("DELETE", f"/admin/projects/{project}/members/{user}", None),
    ]


def call(w: World, who: TestUser | None, method: str, url: str, payload: dict | None = None):
    kw = {"json": payload} if payload is not None else {}
    return w.s.client.request(method, url, headers=who.headers if who else {}, **kw)


def snapshot(w: World) -> dict:
    """What the refused calls could have changed."""
    q = w.conn.execute
    return {
        "users": q("select id, is_admin, is_active from users order by email").fetchall(),
        "projects": q("select id, name from projects order by name").fetchall(),
        "members": q("select * from project_members order by user_id").fetchall(),
        "links": q("select id, revoked_at from share_links order by id").fetchall(),
    }


def test_answers_401_to_every_admin_route_without_a_session(w):
    for method, url, payload in routes(w.loner.id, w.project_id, w.diagram_id, w.link_id):
        res = call(w, None, method, url, payload)
        assert res.status_code == 401, f"{method} {url}"


def test_the_matrix_lists_every_admin_route_the_server_declares():
    """A new /admin route in the server must be added to `routes` (and so be checked for non-admins)."""
    import re

    from conftest import REPO

    source = (REPO / "src" / "qbase" / "admin" / "routes.py").read_text(encoding="utf-8")
    declared = {
        (m.group(1).upper(), "/admin" + re.sub(r"\{[^}]+\}", "{}", m.group(2)))
        for m in re.finditer(r'@router\.(get|post|put|patch|delete)\("([^"]*)"', source)
    }
    ids = {"U": "U", "P": "P", "D": "D", "L": "L"}
    listed = {
        (method, re.sub(r"/(U|P|D|L)(?=/|$)", "/{}", url))
        for method, url, _ in routes(ids["U"], ids["P"], ids["D"], ids["L"])
    }
    assert listed == declared, {"missing": sorted(declared - listed), "extra": sorted(listed - declared)}


def test_answers_404_to_every_admin_route_for_non_admins_and_changes_nothing(w):
    before = snapshot(w)
    for who in (w.editor, w.viewer, w.loner):
        # each targets someone else, and themselves
        for target in (w.loner.id, who.id):
            for method, url, payload in routes(target, w.project_id, w.diagram_id, w.link_id):
                res = call(w, who, method, url, payload)
                assert res.status_code == 404, f"{who.email}: {method} {url}"
                # the same answer as a route that does not exist: nothing says it is there
                assert res.json() == {"error": "not_found"}
    assert snapshot(w) == before


def test_drops_admin_rights_at_once_when_an_admin_is_demoted_session_and_all(w):
    deputy = w.s.register_user("deputy@example.com")
    promote = call(w, w.admin, "PATCH", f"/admin/users/{deputy.id}", {"isAdmin": True, "adminPassword": "Password-123!"})
    assert promote.status_code == 200
    assert call(w, deputy, "GET", "/admin/users").status_code == 200
    # as an admin, the deputy is an owner of every diagram
    assert call(w, deputy, "GET", f"/diagrams/{w.diagram_id}").json()["role"] == "owner"

    demote = call(w, w.admin, "PATCH", f"/admin/users/{deputy.id}", {"isAdmin": False})
    assert demote.status_code == 200
    # the same cookie, no new sign-in
    assert call(w, deputy, "GET", "/admin/users").status_code == 404
    assert call(w, deputy, "GET", f"/diagrams/{w.diagram_id}").status_code == 404
    assert call(w, deputy, "GET", "/auth/me").json()["isAdmin"] is False


class TestWhatAnAdminIsRefused:
    def test_only_grants_the_editor_and_viewer_roles(self, w):
        for role in ("owner", "admin", "EDITOR", ""):
            res = call(w, w.admin, "PUT", f"/admin/projects/{w.project_id}/members/{w.loner.id}", {"role": role})
            assert res.status_code == 400, role
        rows = w.conn.execute("select * from project_members where user_id = %s", (w.loner.id,)).fetchall()
        assert rows == []

    def test_answers_404_for_a_member_of_a_project_or_user_that_does_not_exist(self, w):
        ghost = str(uuid.uuid4())
        no_project = call(w, w.admin, "PUT", f"/admin/projects/{ghost}/members/{w.loner.id}", {"role": "viewer"})
        assert no_project.status_code == 404
        no_user = call(w, w.admin, "PUT", f"/admin/projects/{w.project_id}/members/{ghost}", {"role": "viewer"})
        assert no_user.status_code == 404
        not_member = call(w, w.admin, "DELETE", f"/admin/projects/{w.project_id}/members/{w.loner.id}")
        assert not_member.status_code == 404

    def test_answers_404_for_a_user_or_project_that_does_not_exist(self, w):
        ghost = str(uuid.uuid4())
        assert call(w, w.admin, "DELETE", f"/admin/users/{ghost}").status_code == 404
        assert call(w, w.admin, "PATCH", f"/admin/projects/{ghost}", {"description": "x"}).status_code == 404
        assert call(w, w.admin, "GET", f"/admin/projects/{ghost}/members").status_code == 404

    def test_refuses_a_project_name_that_cannot_be_a_url_and_an_empty_change(self, w):
        bad = call(w, w.admin, "PATCH", f"/admin/projects/{w.project_id}", {"name": "///"})
        assert bad.status_code == 400
        empty = call(w, w.admin, "PATCH", f"/admin/projects/{w.project_id}", {})
        assert empty.status_code == 400
        name = w.conn.execute("select name from projects where id = %s", (w.project_id,)).fetchone()[0]
        assert name == "Test project"

    def test_answers_400_not_500_to_ids_that_are_not_uuids(self, w):
        for method, url, payload in [
            ("PATCH", "/admin/users/42", {"isAdmin": True}),
            ("DELETE", "/admin/users/not-a-uuid", None),
            ("GET", "/admin/projects/1/members", None),
            ("PUT", f"/admin/projects/{w.project_id}/members/x", {"role": "viewer"}),
            ("DELETE", f"/admin/diagrams/{w.diagram_id}/share-links/zzz", None),
        ]:
            res = call(w, w.admin, method, url, payload)
            assert res.status_code == 400, f"{method} {url}"
            assert res.json()["error"] == "invalid_request"
