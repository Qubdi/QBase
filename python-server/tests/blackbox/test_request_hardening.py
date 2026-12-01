"""Port of node-reference:server/test/request-hardening.test.ts (21 cases), black-box.

What the API does with requests that are malformed, oversized, of the wrong type or shaped to attack the parser:
always a 4xx that names no internals, never a 500 and never a change.

Node set bodyLimit 4096 bytes; BODY_LIMIT_KB=4 is exactly that. One app for the file (beforeAll -> module_session).
Replacement: the Node `({}).isAdmin` is undefined check (pollution of the test process's own prototype) cannot be
observed over HTTP; the database check that nobody became an admin stays, and /auth/me is checked as well.
"""

from __future__ import annotations

import json
import re
from urllib.parse import quote

import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser

pytestmark = pytest.mark.config(BODY_LIMIT_KB=4)


@pytest.fixture(scope="module")
def world(module_session: Session) -> dict:
    s = module_session
    admin = s.register_user("admin@example.com")
    editor = s.register_user("editor@example.com")
    diagram_id = s.create_diagram(editor)
    project_id = s.project_for()
    return {"admin": admin, "editor": editor, "diagram_id": diagram_id, "project_id": project_id}


def raw(s: Session, method: str, url: str, body: str, headers: dict | None = None, who: TestUser | None = None):
    return s.client.request(
        method,
        url,
        content=body,
        headers={"content-type": "application/json", **(who.headers if who else {}), **(headers or {})},
    )


class TestBodiesTheParserRefuses:
    """describe('bodies the parser refuses')"""

    @pytest.mark.parametrize(
        ("method", "path", "who_name"),
        [
            ("POST", "/auth/login", None),
            ("POST", "/diagrams", "editor"),
            ("PUT", "/diagrams/:id", "editor"),
            ("POST", "/admin/projects", "admin"),
            ("POST", "/lint", "editor"),
        ],
    )
    def test_answers_400_to_broken_json_on(self, module_session, world, method, path, who_name):
        who = world[who_name] if who_name else None
        res = raw(module_session, method, path.replace(":id", world["diagram_id"]), '{"title": "x",', {}, who)
        assert res.status_code == 400
        assert not re.search(r"at .*\.(js|ts):\d+", res.text)

    def test_answers_415_to_a_form_body_and_400_to_plain_text(self, module_session, world, db):
        s = module_session
        res = raw(s, "POST", "/admin/projects", "name=Planted",
                  {"content-type": "application/x-www-form-urlencoded"}, world["admin"])
        assert res.status_code == 415
        # Fastify reads text/plain as a string, which no route schema takes
        text = raw(s, "POST", "/auth/login", "admin@example.com", {"content-type": "text/plain"}, None)
        assert text.status_code == 400
        assert text.json()["error"] == "invalid_request"
        planted = db.execute("select id from projects where name = %s", ("Planted",)).fetchone()
        assert planted is None

    def test_answers_413_to_a_body_over_the_limit_before_reading_it_all(self, module_session):
        res = raw(
            module_session,
            "POST",
            "/auth/login",
            json.dumps({"email": "admin@example.com", "password": "x" * 10_000}),
            {},
            None,
        )
        assert res.status_code == 413

    def test_refuses_proto_and_constructor_prototype_keys_outright(self, module_session, world, db):
        for body in [
            '{"name":"Polluted","__proto__":{"isAdmin":true}}',
            '{"name":"Polluted","constructor":{"prototype":{"isAdmin":true}}}',
        ]:
            res = raw(module_session, "POST", "/admin/projects", body, {}, world["admin"])
            assert res.status_code == 400
        # nobody became an admin (the Node check on the shared prototype of the test process is not observable here)
        row = db.execute("select is_admin from users where id = %s", (world["editor"].id,)).fetchone()
        assert row[0] is False
        me = module_session.client.get("/auth/me", headers=world["editor"].headers)
        assert me.json()["isAdmin"] is False

    def test_does_not_take_the_role_from_a_body_sent_by_a_non_admin(self, module_session, world):
        res = raw(
            module_session,
            "PUT",
            f"/diagrams/{world['diagram_id']}",
            json.dumps({"title": "Mine now", "role": "owner", "isAdmin": True}),
            None,
            world["editor"],
        )
        assert res.status_code == 200
        assert res.json()["role"] == "editor"
        me = module_session.client.get("/auth/me", headers=world["editor"].headers)
        assert me.json()["isAdmin"] is False


class TestValuesTheSchemasRefuse:
    """describe('values the schemas refuse')"""

    @pytest.mark.parametrize(
        "change",
        [
            {"title": "   "},
            {"title": "x" * 201},
            {"title": 42},
            {"content": {**SAMPLE_CONTENT, "tables": "all"}},
            {"content": "DROP TABLE users"},
            {"autoPublish": "yes"},
            {},
        ],
        ids=[
            "an empty title",
            "a title over 200 characters",
            "a title that is not a string",
            "tables that are not a list",
            "a content that is a string",
            "autoPublish as a string",
            "nothing to change",
        ],
    )
    def test_answers_400_to_a_save_with_and_keeps_the_diagram(self, module_session, world, db, change):
        s, editor, did = module_session, world["editor"], world["diagram_id"]
        sql = "select updated_at from diagrams where id = %s"
        before = db.execute(sql, (did,)).fetchone()
        res = s.client.put(
            f"/diagrams/{did}", headers=editor.headers, json=s.with_base(editor, did, change)
        )
        assert res.status_code == 400
        assert res.json()["error"] == "invalid_request"
        after = db.execute(sql, (did,)).fetchone()
        assert after[0] == before[0]

    def test_answers_400_to_paging_past_what_it_allows(self, module_session, world):
        for query in ["limit=0", "limit=501", "offset=-1", "limit=abc"]:
            res = module_session.client.get(f"/diagrams?{query}", headers=world["editor"].headers)
            assert res.status_code == 400, query

    def test_treats_search_text_as_text_not_as_a_pattern_or_sql(self, module_session, world):
        s = module_session
        for q in ["%' or '1'='1", "%", "_", "\\"]:
            res = s.client.get(f"/projects?q={quote(q, safe='')}", headers=world["editor"].headers)
            assert res.status_code == 200, q
            assert res.json()["items"] == [], q
        # the same search an admin makes over every account
        everyone = s.client.get(f"/admin/users?q={quote('%', safe='')}", headers=world["admin"].headers)
        assert everyone.json()["items"] == []


class TestTextPostgresCannotStore:
    """describe('text Postgres cannot store')"""

    def test_srv_047_answers_a_diagram_title_with_a_nul_character_as_a_client_error(self, module_session, world):
        res = module_session.client.post(
            "/diagrams",
            headers=world["editor"].headers,
            json={"title": "bad\u0000title", "content": SAMPLE_CONTENT, "projectId": world["project_id"]},
        )
        assert res.status_code == 400

    def test_srv_047_answers_diagram_content_with_a_nul_character_as_a_client_error(self, module_session, world):
        res = module_session.client.post(
            "/diagrams",
            headers=world["editor"].headers,
            json={
                "title": "NUL content",
                "content": {**SAMPLE_CONTENT, "name": "bad\u0000name"},
                "projectId": world["project_id"],
            },
        )
        assert res.status_code == 400

    def test_answers_a_sign_in_with_a_nul_character_in_the_password_as_a_failed_sign_in(
        self, module_session, world
    ):
        res = module_session.client.post(
            "/auth/login", json={"email": "admin@example.com", "password": "Pass\u0000word"}
        )
        assert res.status_code == 401
