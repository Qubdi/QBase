"""The route half of node-reference:server/test/audit-meta.test.ts (14 of 18 cases; the 4 cleanMeta cases are in
tests/unit/test_clean_meta.py). Black-box.

Node ran the `describe` blocks in order over shared state (projectId, targetId, diagramId); the classes below keep
that order and the shared state in `State`.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from helpers import Session, TestUser

PASSWORD = "Password-123!"


class State:
    project_id: str
    target_id: str
    diagram_id: str
    diagram_project_id: str


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = State()
    w.s = s
    w.admin = s.register_user("admin@example.com")
    w.member = s.register_user("member@example.com")
    w.conn = psycopg.connect(database_url, autocommit=True)
    yield w
    w.conn.close()


def call(w, user: TestUser, method: str, url: str, payload=None):
    kw = {"json": payload} if payload is not None else {}
    return w.s.client.request(method, url, headers=user.headers, **kw)


def latest(w, action: str) -> dict:
    """The newest audit row with this action, as an admin sees it."""
    res = call(w, w.admin, "GET", f"/admin/audit?action={action}&limit=1")
    assert res.status_code == 200
    return res.json()["items"][0]


class TestProjectsAndMembers:
    def test_records_the_project_on_create_and_on_rename(self, w):
        created = call(w, w.admin, "POST", "/admin/projects", {"name": "Billing"})
        assert created.status_code == 201
        w.project_id = created.json()["id"]
        assert latest(w, "project.create")["meta"] == {"projectId": w.project_id, "name": "Billing"}

        call(w, w.admin, "PATCH", f"/admin/projects/{w.project_id}", {"name": "Billing and invoices"})
        assert latest(w, "project.update")["meta"] == {"projectId": w.project_id, "name": "Billing and invoices"}

    def test_records_who_was_given_which_role_and_who_was_removed(self, w):
        call(w, w.admin, "PUT", f"/admin/projects/{w.project_id}/members/{w.member.id}", {"role": "viewer"})
        assert latest(w, "project.member_set")["meta"] == {
            "projectId": w.project_id,
            "targetUserId": w.member.id,
            "role": "viewer",
        }
        call(w, w.admin, "DELETE", f"/admin/projects/{w.project_id}/members/{w.member.id}")
        assert latest(w, "project.member_remove")["meta"] == {"projectId": w.project_id, "targetUserId": w.member.id}

    def test_keeps_the_name_of_a_project_that_has_been_deleted(self, w):
        gone = call(w, w.admin, "DELETE", f"/admin/projects/{w.project_id}", {"adminPassword": PASSWORD})
        assert gone.status_code == 204
        assert latest(w, "project.delete")["meta"] == {
            "projectId": w.project_id,
            "name": "Billing and invoices",
            "diagrams": 0,
        }


class TestUsers:
    # an account appears at the person's first sign-in (QAuth makes people), so there is no create action and no
    # password change to record; promoting and disabling remain
    def test_records_what_an_update_changed(self, w):
        target = w.s.register_user("target@example.com")
        w.target_id = target.id
        call(w, w.admin, "PATCH", f"/admin/users/{w.target_id}", {"isAdmin": True, "adminPassword": PASSWORD})
        assert latest(w, "user.update")["meta"] == {
            "targetUserId": w.target_id,
            "changed": ["isAdmin"],
            "isAdmin": True,
        }
        # a revoke is told from a grant by the new value
        call(w, w.admin, "PATCH", f"/admin/users/{w.target_id}", {"isAdmin": False})
        assert latest(w, "user.update")["meta"] == {
            "targetUserId": w.target_id,
            "changed": ["isAdmin"],
            "isAdmin": False,
        }

    def test_records_a_disable_and_an_enable_under_their_own_actions(self, w):
        call(w, w.admin, "PATCH", f"/admin/users/{w.target_id}", {"isActive": False})
        assert latest(w, "user.disable")["meta"] == {"targetUserId": w.target_id, "changed": ["isActive"]}
        call(w, w.admin, "PATCH", f"/admin/users/{w.target_id}", {"isActive": True})
        assert latest(w, "user.enable")["meta"] == {"targetUserId": w.target_id, "changed": ["isActive"]}

    def test_records_the_id_of_a_deleted_user(self, w):
        gone = call(w, w.admin, "DELETE", f"/admin/users/{w.target_id}")
        assert gone.status_code == 204
        assert latest(w, "user.delete")["meta"] == {"targetUserId": w.target_id}

    def test_never_holds_an_email_address_so_the_log_outlives_an_erased_account(self, w):
        everything = call(w, w.admin, "GET", "/admin/audit?limit=100")
        metas = [r["meta"] for r in everything.json()["items"] if r["meta"]]
        assert len(metas) > 0
        assert "@" not in str(metas)


class TestDiagrams:
    def test_records_the_project_and_title_on_create(self, w):
        w.diagram_id = w.s.create_diagram(w.admin, "Orders")
        w.diagram_project_id = call(w, w.admin, "GET", f"/diagrams/{w.diagram_id}").json()["projectId"]
        row = latest(w, "diagram.create")
        assert row["diagramId"] == w.diagram_id
        assert row["meta"] == {"projectId": w.diagram_project_id, "name": "Orders"}

    def test_leaves_a_save_without_meta_it_is_the_most_frequent_action(self, w):
        saved = call(w, w.admin, "PUT", f"/diagrams/{w.diagram_id}", {"title": "Orders v2"})
        assert saved.status_code == 200
        row = latest(w, "diagram.update")
        assert row["diagramId"] == w.diagram_id
        assert row["meta"] is None

    def test_records_the_version_on_every_publish(self, w):
        call(w, w.admin, "POST", f"/diagrams/{w.diagram_id}/publish", {})
        assert latest(w, "diagram.publish")["meta"] == {"version": 1}
        call(w, w.admin, "POST", f"/diagrams/{w.diagram_id}/publish", {})
        assert latest(w, "diagram.publish")["meta"] == {"version": 2}

    def test_records_the_version_of_an_automatic_publish_on_save_too(self, w):
        current = call(w, w.admin, "GET", f"/diagrams/{w.diagram_id}").json()
        saved = call(
            w,
            w.admin,
            "PUT",
            f"/diagrams/{w.diagram_id}",
            {
                "autoPublish": True,
                "content": {**current["content"], "name": "Changed for auto publish"},
                "baseUpdatedAt": current["updatedAt"],
            },
        )
        assert saved.status_code == 200
        assert latest(w, "diagram.publish")["meta"] == {"version": 3}

    def test_keeps_the_title_of_a_diagram_that_has_been_deleted(self, w):
        gone = call(w, w.admin, "DELETE", f"/diagrams/{w.diagram_id}")
        assert gone.status_code == 204
        row = latest(w, "diagram.delete")
        assert row["diagramId"] == w.diagram_id
        assert row["meta"] == {"projectId": w.diagram_project_id, "name": "Orders v2"}


class TestShareLinks:
    def test_records_the_link_and_its_access_never_the_token(self, w):
        diagram_id = w.s.create_diagram(w.admin, "Shared")
        created = call(w, w.admin, "POST", f"/diagrams/{diagram_id}/share-links", {"access": "anyone"})
        assert created.status_code == 201
        link_id, token = created.json()["id"], created.json()["token"]
        row = latest(w, "share.create")
        assert row["diagramId"] == diagram_id
        assert row["meta"] == {"linkId": link_id, "access": "anyone"}

        call(w, w.admin, "PATCH", f"/diagrams/{diagram_id}/share-links/{link_id}", {"access": "signed_in"})
        assert latest(w, "share.update")["meta"] == {"linkId": link_id, "access": "signed_in"}

        # expiry and live are recorded when the request changed them
        expires_at = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(timespec="milliseconds").replace(
            "+00:00", "Z"
        )
        call(w, w.admin, "PATCH", f"/diagrams/{diagram_id}/share-links/{link_id}", {"expiresAt": expires_at, "live": True})
        assert latest(w, "share.update")["meta"] == {
            "linkId": link_id,
            "access": "signed_in",
            "expiresAt": expires_at,
            "live": True,
        }

        again = call(w, w.admin, "POST", f"/diagrams/{diagram_id}/share-links/{link_id}/regenerate")
        assert again.status_code == 200
        assert latest(w, "share.regenerate")["meta"] == {"linkId": link_id}

        call(w, w.admin, "DELETE", f"/diagrams/{diagram_id}/share-links/{link_id}")
        revoked = latest(w, "share.revoke")["meta"]
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT.*", revoked.pop("madeAt"))
        assert revoked == {"linkId": link_id, "access": "signed_in"}

        everything = call(w, w.admin, "GET", "/admin/audit?limit=100").text
        assert token not in everything
        assert again.json()["token"] not in everything


def test_lists_a_row_written_without_meta_as_null(w):
    w.conn.execute("insert into audit_log (user_id, action) values (%s, 'user.register')", (w.admin.id,))
    assert latest(w, "user.register")["meta"] is None
