"""Port of node-reference:server/test/admin-projects.test.ts (40 cases): admin panel and projects. Black-box.

Node ran the `describe` blocks in order over shared state; the classes below keep that order and the state in `W`.
Replacements (the observable stays the same, the Node-only mechanism goes):
  - SRV-046 (onLinkChanged listener): the diagrams get live share links and a live viewer is open on each
    (GET /s/{token}/events); once the project delete answers 204 both streams must be ended by the server.
    The links are made through the API (the token is only known then), the diagrams too.
  - the audit rollback trigger, the SQL-inserted diagrams, the diagram_locks wipe and the uncommitted-insert race are
    plain SQL through psycopg; Promise.all becomes threads.
"""

from __future__ import annotations

import contextlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import psycopg
import pytest
from psycopg.types.json import Jsonb

from helpers import SAMPLE_CONTENT, TEST_QAUTH_PASSWORD, Session, TestUser, wait_for_lock_waiter

PROOF = {"adminPassword": TEST_QAUTH_PASSWORD}
MISSING = "00000000-0000-4000-8000-000000000000"


class W:
    s: Session
    conn: psycopg.Connection
    admin: TestUser
    editor: TestUser
    viewer: TestUser
    stranger: TestUser
    project_id: str
    diagram_id: str


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = W()
    w.s, w.database_url = s, database_url
    w.conn = psycopg.connect(database_url, autocommit=True)
    w.admin = s.register_user("admin@example.com")
    w.editor = s.register_user("editor@example.com")
    w.viewer = s.register_user("viewer@example.com")
    w.stranger = s.register_user("stranger@example.com")
    p = call(w, "POST", "/admin/projects", w.admin, {"name": "Billing", "description": "Billing schemas"})
    w.project_id = p.json()["id"]
    call(w, "PUT", f"/admin/projects/{w.project_id}/members/{w.editor.id}", w.admin, {"role": "editor"})
    call(w, "PUT", f"/admin/projects/{w.project_id}/members/{w.viewer.id}", w.admin, {"role": "viewer"})
    d = call(w, "POST", "/diagrams", w.editor, {"title": "Invoices", "content": SAMPLE_CONTENT, "projectId": w.project_id})
    w.diagram_id = d.json()["id"]
    # viewers are shown published diagrams only
    call(w, "POST", f"/diagrams/{w.diagram_id}/publish", w.editor, {})
    yield w
    w.conn.close()


def call(w, method: str, url: str, user: TestUser | None = None, payload=None):
    kw: dict = {}
    if user is not None:
        kw["headers"] = user.headers
    if payload is not None:
        kw["json"] = payload
    return w.s.client.request(method, url, **kw)


def insert_diagram(w, project_id: str, title: str, conn=None) -> str:
    cur = (conn or w.conn).execute(
        "insert into diagrams (owner_id, project_id, title, content) values (%s, %s, %s, %s) returning id",
        (w.admin.id, project_id, title, Jsonb(SAMPLE_CONTENT)),
    )
    return str(cur.fetchone()[0])


def n(w, sql: str, params: tuple) -> int:
    return w.conn.execute(sql, params).fetchone()[0]


class TestAdminOnlyAccess:
    def test_rejects_anonymous_requests_with_401(self, w):
        assert call(w, "GET", "/admin/users").status_code == 401

    def test_hides_the_admin_api_from_non_admins_with_404(self, w):
        for u in (w.editor, w.viewer, w.stranger):
            assert call(w, "GET", "/admin/users", u).status_code == 404
            assert call(w, "GET", "/admin/projects", u).status_code == 404
            create = call(w, "POST", "/admin/users", u, {"email": "sneaky@example.com", "password": "Password-123!"})
            assert create.status_code == 404
            proj = call(w, "POST", "/admin/projects", u, {"name": "Mine"})
            assert proj.status_code == 404

    def test_creates_a_user_at_qauth_with_the_password_given_and_signs_them_in_with_it(self, w):
        body = {"email": "New.Person@Example.com", "password": "Password-123!"}
        # QAuth wants the admin's own password first
        no_proof = call(w, "POST", "/admin/users", w.admin, body)
        assert no_proof.status_code == 403 and no_proof.json() == {"error": "step_up_required"}
        res = call(w, "POST", "/admin/users", w.admin, {**body, **PROOF})
        assert res.status_code == 201
        assert res.json()["email"] == "new.person@example.com" and res.json()["isAdmin"] is False
        assert call(w, "POST", "/admin/users", w.admin, {**body, **PROOF}).status_code == 409
        # the new person signs in with that password and is not an admin
        login = w.s.login_user("new.person@example.com", "Password-123!")
        assert call(w, "GET", "/auth/me", login).json()["isAdmin"] is False
        promote = call(w, "PATCH", f"/admin/users/{login.id}", w.admin, {"isAdmin": True, "adminPassword": "Password-123!"})
        assert promote.status_code == 200
        assert call(w, "GET", "/auth/me", login).json()["isAdmin"] is True

    def test_lists_users_with_their_project_counts(self, w):
        res = call(w, "GET", "/admin/users", w.admin)
        row = next(u for u in res.json()["items"] if u["email"] == "editor@example.com")
        assert row["projects"] == 1

    def test_does_not_reset_a_password_that_is_qauths_and_the_person_stays_signed_in(self, w):
        target = w.s.register_user("reset@example.com")
        reset = call(w, "PATCH", f"/admin/users/{target.id}", w.admin, {"password": "Brand-new-password-1!"})
        assert reset.status_code == 409
        assert reset.json() == {"error": "managed_by_qauth"}
        assert call(w, "GET", "/auth/me", target).status_code == 200


class TestProjects:
    def test_rejects_duplicate_project_names(self, w):
        assert call(w, "POST", "/admin/projects", w.admin, {"name": "Billing"}).status_code == 409

    def test_lists_members_of_a_project_with_their_roles(self, w):
        res = call(w, "GET", f"/admin/projects/{w.project_id}/members", w.admin)
        roles = {m["email"]: m["role"] for m in res.json()}
        assert roles["editor@example.com"] == "editor"
        assert roles["viewer@example.com"] == "viewer"

    def test_shows_each_user_only_the_projects_they_were_assigned(self, w):
        mine = call(w, "GET", "/projects", w.viewer).json()
        assert len(mine["items"]) == 1
        assert mine["items"][0]["id"] == w.project_id and mine["items"][0]["role"] == "viewer"
        assert mine["total"] == 1
        assert call(w, "GET", "/projects", w.stranger).json()["items"] == []
        assert len(call(w, "GET", "/projects", w.admin).json()["items"]) >= 1

    def test_changes_a_role_by_assigning_again_and_removes_access_on_unassign(self, w):
        temp = w.s.register_user("temp@example.com")

        def put(role):
            return call(w, "PUT", f"/admin/projects/{w.project_id}/members/{temp.id}", w.admin, {"role": role})

        assert put("viewer").status_code == 200
        assert call(w, "GET", f"/diagrams/{w.diagram_id}", temp).status_code == 200
        assert call(w, "PUT", f"/diagrams/{w.diagram_id}", temp, {"title": "nope"}).status_code == 403
        put("editor")
        assert call(w, "PUT", f"/diagrams/{w.diagram_id}", temp, {"title": "Invoices"}).status_code == 200
        dele = call(w, "DELETE", f"/admin/projects/{w.project_id}/members/{temp.id}", w.admin)
        assert dele.status_code == 204
        assert call(w, "GET", f"/diagrams/{w.diagram_id}", temp).status_code == 404


class TestPermissionsOnProjectDiagrams:
    def test_lets_members_read_strangers_see_nothing(self, w):
        for u, code in ((w.viewer, 200), (w.editor, 200), (w.admin, 200), (w.stranger, 404)):
            assert call(w, "GET", f"/diagrams/{w.diagram_id}", u).status_code == code

    def test_lets_editors_write_but_not_viewers(self, w):
        # the admin's earlier save still holds the diagram's edit lock
        w.conn.execute("delete from diagram_locks")
        ok = call(w, "PUT", f"/diagrams/{w.diagram_id}", w.editor, {"title": "Invoices v2"})
        assert ok.status_code == 200
        no = call(w, "PUT", f"/diagrams/{w.diagram_id}", w.viewer, {"title": "hijack"})
        assert no.status_code == 403
        publish = call(w, "POST", f"/diagrams/{w.diagram_id}/publish", w.viewer, {})
        assert publish.status_code == 403

    def test_lets_only_admins_delete_a_project_diagram(self, w):
        assert call(w, "DELETE", f"/diagrams/{w.diagram_id}", w.editor).status_code == 403
        assert call(w, "DELETE", f"/diagrams/{w.diagram_id}", w.viewer).status_code == 403

    def test_only_lets_writers_create_diagrams_in_a_project(self, w):
        body = {"title": "X", "content": SAMPLE_CONTENT, "projectId": w.project_id}
        assert call(w, "POST", "/diagrams", w.viewer, body).status_code == 403
        assert call(w, "POST", "/diagrams", w.stranger, body).status_code == 404
        assert call(w, "POST", "/diagrams", w.admin, body).status_code == 201
        missing = call(w, "POST", "/diagrams", w.editor, {**body, "projectId": MISSING})
        assert missing.status_code == 404

    def test_lists_project_diagrams_for_members_and_admins_only(self, w):
        def ids(u):
            return [d["id"] for d in call(w, "GET", "/diagrams", u).json()]

        assert w.diagram_id in ids(w.editor)
        assert w.diagram_id in ids(w.viewer)
        assert w.diagram_id in ids(w.admin)
        assert w.diagram_id not in ids(w.stranger)
        row = next(d for d in call(w, "GET", "/diagrams", w.editor).json() if d["id"] == w.diagram_id)
        assert row["role"] == "editor"
        assert row["projectId"] == w.project_id

    def test_gives_viewers_only_published_content(self, w):
        call(w, "POST", f"/diagrams/{w.diagram_id}/publish", w.editor, {})
        call(w, "PUT", f"/diagrams/{w.diagram_id}", w.editor, {"title": "Draft rename"})
        row = next(d for d in call(w, "GET", "/diagrams", w.viewer).json() if d["id"] == w.diagram_id)
        assert row["title"] != "Draft rename"

    def test_shows_project_members_on_the_diagram_read_only(self, w):
        listing = call(w, "GET", f"/diagrams/{w.diagram_id}/members", w.editor)
        assert listing.status_code == 200
        assert "editor@example.com" in [m["email"] for m in listing.json()]
        add = call(w, "POST", f"/diagrams/{w.diagram_id}/members", w.admin, {"email": "stranger@example.com", "role": "viewer"})
        assert add.status_code == 404

    def test_refuses_to_create_a_diagram_without_a_project(self, w):
        for u in (w.admin, w.editor):
            res = call(w, "POST", "/diagrams", u, {"title": "Loose", "content": SAMPLE_CONTENT})
            assert res.status_code == 400


class TestProjectUrlsSlugs:
    def create(self, w, name: str):
        return call(w, "POST", "/admin/projects", w.admin, {"name": name})

    def test_gives_every_project_a_url_piece_built_from_its_name(self, w):
        res = self.create(w, "Merme Team")
        assert res.status_code == 201
        assert res.json()["slug"] == "Merme-Team"
        first = next(p for p in call(w, "GET", "/admin/projects", w.admin).json()["items"] if p["id"] == w.project_id)
        assert first["slug"] == "Billing"

    def test_shows_the_slug_to_members_so_the_app_can_build_billing_diagrams(self, w):
        mine = call(w, "GET", "/projects", w.viewer).json()
        assert mine["items"][0]["id"] == w.project_id
        assert mine["items"][0]["slug"] == "Billing"
        everyone = call(w, "GET", "/projects", w.admin).json()
        assert all(p["slug"] for p in everyone["items"])

    def test_rejects_names_that_cannot_be_a_url_or_that_shadow_an_app_path(self, w):
        assert self.create(w, "???").json()["error"] == "invalid_name"
        for name in ("admin", "Diagrams", "S", "templates"):
            res = self.create(w, name)
            assert res.status_code == 400, name
            assert res.json()["error"] == "reserved_name", name

    def test_refuses_a_name_whose_url_is_already_taken_ignoring_case_and_spacing(self, w):
        for name in ("billing", "BILLING", " Billing ", "Merme  Team"):
            assert self.create(w, name).status_code == 409, name

    def test_changes_the_url_when_the_project_is_renamed_and_frees_the_old_one(self, w):
        p = self.create(w, "Old Name").json()
        renamed = call(w, "PATCH", f"/admin/projects/{p['id']}", w.admin, {"name": "New Name"})
        assert renamed.status_code == 200
        assert renamed.json()["slug"] == "New-Name"
        assert self.create(w, "Old Name").status_code == 201

    def test_lets_a_project_keep_its_own_url_when_only_the_description_changes(self, w):
        res = call(w, "PATCH", f"/admin/projects/{w.project_id}", w.admin, {"description": "Billing schemas (updated)"})
        assert res.status_code == 200
        assert res.json()["slug"] == "Billing"

    def test_rejects_renaming_a_project_onto_another_projects_url(self, w):
        p = self.create(w, "Rename Me").json()
        res = call(w, "PATCH", f"/admin/projects/{p['id']}", w.admin, {"name": "billing"})
        assert res.status_code == 409

    def test_tells_diagrams_which_project_they_are_in(self, w):
        res = call(w, "GET", f"/diagrams/{w.diagram_id}", w.editor)
        assert res.json()["projectId"] == w.project_id


class TestProjectListOrder:
    # created one after another: Mango, Apple, Zebra (the search keeps the other tests' projects out of the list)
    @pytest.fixture(autouse=True)
    def sort_projects(self, w, request):
        if getattr(w, "sorted_projects", False):
            return
        w.sorted_projects = True
        for name in ("Sortx Mango", "Sortx Apple", "Sortx Zebra"):
            call(w, "POST", "/admin/projects", w.admin, {"name": name})
            time.sleep(0.005)

    def names(self, w, query: str) -> list[str]:
        return [p["name"] for p in call(w, "GET", f"/admin/projects?q=Sortx{query}", w.admin).json()["items"]]

    def test_is_by_name_a_to_z_unless_asked_otherwise(self, w):
        everything = ["Sortx Apple", "Sortx Mango", "Sortx Zebra"]
        assert self.names(w, "") == everything
        assert self.names(w, "&sort=name_asc") == everything

    def test_can_be_by_name_z_to_a(self, w):
        assert self.names(w, "&sort=name_desc") == ["Sortx Zebra", "Sortx Mango", "Sortx Apple"]

    def test_can_be_by_creation_date_newest_or_oldest_first(self, w):
        assert self.names(w, "&sort=created_desc") == ["Sortx Zebra", "Sortx Apple", "Sortx Mango"]
        assert self.names(w, "&sort=created_asc") == ["Sortx Mango", "Sortx Apple", "Sortx Zebra"]

    def test_keeps_the_order_across_pages(self, w):
        first = call(w, "GET", "/admin/projects?q=Sortx&sort=name_desc&limit=2", w.admin)
        second = call(w, "GET", "/admin/projects?q=Sortx&sort=name_desc&limit=2&page=2", w.admin)
        assert [p["name"] for p in first.json()["items"]] == ["Sortx Zebra", "Sortx Mango"]
        assert [p["name"] for p in second.json()["items"]] == ["Sortx Apple"]

    def test_refuses_an_unknown_order(self, w):
        assert call(w, "GET", "/admin/projects?sort=random", w.admin).status_code == 400


class TestCleanupRules:
    def new_project(self, w, name: str) -> dict:
        return call(w, "POST", "/admin/projects", w.admin, {"name": name}).json()

    def test_deletes_a_project_together_with_its_diagrams_and_everything_attached(self, w):
        p = self.new_project(w, "Doomed")
        d = insert_diagram(w, p["id"], "Inside")
        res = call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, PROOF)
        assert res.status_code == 204
        assert n(w, "select count(*) from diagrams where id = %s", (d,)) == 0
        assert call(w, "GET", f"/admin/projects/{p['id']}/members", w.admin).status_code == 404

    def test_srv_046_tells_the_open_share_streams_of_its_diagrams_that_their_links_are_gone_once_the_delete_is_done(self, w):
        p = self.new_project(w, "Doomed links")
        tokens = []
        for title in ("One", "Two"):
            made = call(w, "POST", "/diagrams", w.admin, {"title": title, "content": SAMPLE_CONTENT, "projectId": p["id"]})
            diagram = made.json()["id"]
            call(w, "POST", f"/diagrams/{diagram}/publish", w.admin, {})
            link = call(w, "POST", f"/diagrams/{diagram}/share-links", w.admin, {"live": True})
            assert link.status_code == 201
            tokens.append(link.json()["token"])
        timeout = httpx.Timeout(10, read=5)
        with contextlib.ExitStack() as stack:
            viewer = stack.enter_context(httpx.Client(base_url=w.s.base_url, timeout=timeout))
            streams = [stack.enter_context(viewer.stream("GET", f"/s/{t}/events")) for t in tokens]
            assert [s.status_code for s in streams] == [200, 200]
            res = call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, PROOF)
            assert res.status_code == 204
            for stream in streams:
                for _ in stream.iter_raw():  # ends when the server closes it; a ReadTimeout fails the case
                    pass

    def test_sec_048_asks_for_the_admins_own_password_before_it_deletes_anything(self, w):
        p = self.new_project(w, "Needs proof")
        d = insert_diagram(w, p["id"], "Inside")

        def intact():
            return (
                n(w, "select count(*) from projects where id = %s", (p["id"],)),
                n(w, "select count(*) from diagrams where id = %s", (d,)),
            )

        # a stolen session sends nothing more than the cookie
        none = call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin)
        assert none.status_code == 403
        assert none.json() == {"error": "step_up_required"}
        assert intact() == (1, 1)

        wrong = call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, {"adminPassword": "not-it"})
        assert wrong.status_code == 403
        assert wrong.json() == {"error": "wrong_password"}
        assert intact() == (1, 1)

        ok = call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, PROOF)
        assert ok.status_code == 204
        assert intact() == (0, 0)

    def test_sec_048_asks_before_saying_a_project_does_not_exist_so_a_probe_learns_nothing(self, w):
        assert call(w, "DELETE", f"/admin/projects/{MISSING}", w.admin).status_code == 403

    def test_answers_404_for_a_project_that_does_not_exist(self, w):
        assert call(w, "DELETE", f"/admin/projects/{MISSING}", w.admin, PROOF).status_code == 404

    def test_writes_the_delete_audit_row_in_the_delete_transaction_no_row_when_the_delete_rolls_back(self, w):
        p = self.new_project(w, "Rolls back")
        before = n(w, "select count(*) from audit_log where action = 'project.delete'", ())
        # a trigger that refuses the audit row makes the whole delete fail
        w.conn.execute(
            "create function aud_refuse_project_delete() returns trigger language plpgsql as "
            "$$ begin if new.action = 'project.delete' then raise exception 'refused'; end if; return new; end $$"
        )
        w.conn.execute(
            "create trigger aud_refuse before insert on audit_log for each row execute function aud_refuse_project_delete()"
        )
        try:
            res = call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, PROOF)
            assert res.status_code == 500
        finally:
            w.conn.execute("drop trigger aud_refuse on audit_log")
            w.conn.execute("drop function aud_refuse_project_delete()")
        assert n(w, "select count(*) from projects where id = %s", (p["id"],)) == 1
        assert n(w, "select count(*) from audit_log where action = 'project.delete'", ()) == before

    def test_takes_a_diagram_created_at_the_same_moment_along_instead_of_failing_with_500(self, w):
        p = self.new_project(w, "Race")
        # a diagram inserted but not yet committed holds a share lock on the project row
        inserting = psycopg.connect(w.database_url)
        try:
            created = insert_diagram(w, p["id"], "Late", conn=inserting)
            outcome: dict = {}
            deleting = threading.Thread(
                target=lambda: outcome.update(res=call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, PROOF))
            )
            deleting.start()
            # the delete is waiting for the insert; let it commit
            wait_for_lock_waiter(w.database_url)
            inserting.commit()
        finally:
            inserting.close()
        deleting.join(30)
        assert outcome["res"].status_code == 204
        assert n(w, "select count(*) from diagrams where id = %s", (created,)) == 0

    def test_deletes_an_empty_project(self, w):
        p = self.new_project(w, "Scratch")
        assert call(w, "DELETE", f"/admin/projects/{p['id']}", w.admin, PROOF).status_code == 204

    def test_keeps_project_diagrams_when_their_creator_is_deleted(self, w):
        author = w.s.register_user("author@example.com")
        call(w, "PUT", f"/admin/projects/{w.project_id}/members/{author.id}", w.admin, {"role": "editor"})
        d = call(w, "POST", "/diagrams", author, {"title": "By author", "content": SAMPLE_CONTENT, "projectId": w.project_id})
        diagram_id = d.json()["id"]
        assert call(w, "DELETE", f"/admin/users/{author.id}", w.admin).status_code == 204
        owner = w.conn.execute("select owner_id from diagrams where id = %s", (diagram_id,)).fetchone()
        assert owner is not None
        assert str(owner[0]) == w.admin.id
        assert n(w, "select count(*) from sessions where user_id = %s", (author.id,)) == 0


def test_answers_409_not_500_when_two_requests_race_to_create_the_same_name(w):
    def create(_):
        return call(w, "POST", "/admin/projects", w.admin, {"name": "Raced project"}).status_code

    with ThreadPoolExecutor(3) as pool:
        statuses = sorted(pool.map(create, range(3)))
    assert statuses == [201, 409, 409]
    # two first sign-ins of the same new person make one account, not a failure
    w.s.fake.add_person("raced@example.com", TEST_QAUTH_PASSWORD)

    def sign_in(_):
        return w.s.client.post("/auth/login", json={"email": "raced@example.com", "password": TEST_QAUTH_PASSWORD})

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(sign_in, range(2)))
    assert [r.status_code for r in results] == [200, 200]
    assert results[0].json()["id"] == results[1].json()["id"]
