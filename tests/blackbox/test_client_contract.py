"""Port of node-reference:server/test/client-contract.test.ts (4 cases), black-box.

The Node test checks real answers against the editor's zod schemas (src/lib/qubdi/api-schemas.ts). Python cannot run
zod, so web/scripts/api-schemas/export.mjs exports those schemas to JSON Schema (draft 2020-12) in
tests/_spec/fixtures/api-schemas.json, and the answers are validated against that with `jsonschema`. The Node test
also had a POST /admin/users shape check; it went with the local sign-in. Case names are the Node titles in snake_case.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx
import pytest
from jsonschema import Draft202012Validator

from conftest import FIXTURES
from helpers import SAMPLE_CONTENT, Session, TestUser

SCHEMAS: dict[str, Any] = json.loads((FIXTURES / "api-schemas.json").read_text())


def accepts(schema: str, body: Any, what: str) -> None:
    """The editor's check of an answer, by the name the schema has in api-schemas.json."""
    errors = list(Draft202012Validator(SCHEMAS[schema]).iter_errors(body))
    assert not errors, f"{what}: " + json.dumps([f"{'/'.join(map(str, e.path))}: {e.message}" for e in errors])


class Ctx:
    s: Session
    admin: TestUser
    editor: TestUser
    viewer: TestUser
    project_id: str
    diagram_id: str

    def call(self, who: TestUser, method: str, url: str, payload: dict | None = None) -> Any:
        res = self.s.client.request(
            method, url, headers=who.headers, **({"json": payload} if payload is not None else {})
        )
        assert res.status_code in (200, 201, 202), f"{method} {url}: {res.text}"
        return res.json()


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.admin = s.register_user("admin@example.com")
    c.editor = s.register_user("editor@example.com")
    c.viewer = s.register_user("viewer@example.com")
    c.project_id = s.project_for()
    s.grant(c.editor, "editor")
    s.grant(c.viewer, "viewer")
    c.diagram_id = s.create_diagram(c.editor)
    return c


class TestTheEditorAcceptsWhatTheServerAnswers:
    """describe('the editor accepts what the server answers'): one app for the file (beforeAll)"""

    def test_projects_and_diagrams_for_a_writer_and_for_a_viewer(self, ctx):
        call, editor, viewer, s = ctx.call, ctx.editor, ctx.viewer, ctx.s
        diagram_id = ctx.diagram_id
        accepts("page(myProject)", call(editor, "GET", "/projects"), "project list")
        accepts("myProject", call(editor, "GET", f"/projects/{ctx.project_id}"), "project")
        created = call(
            editor,
            "POST",
            "/diagrams",
            {"title": "Contract", "content": SAMPLE_CONTENT, "projectId": ctx.project_id},
        )
        accepts("remoteDiagram", created, "created diagram")
        accepts("diagramList", call(editor, "GET", "/diagrams"), "diagram list")
        accepts("diagramSummary", call(editor, "GET", f"/diagrams/{diagram_id}/summary"), "summary")
        accepts("remoteDiagram", call(editor, "GET", f"/diagrams/{diagram_id}"), "diagram")
        accepts("publishStatusOnly", call(editor, "GET", f"/diagrams/{diagram_id}/publish-status"), "publish status")
        accepts(
            "lockAnswer",
            call(editor, "POST", f"/diagrams/{diagram_id}/lock", {"editorId": "tab-contract-1"}),
            "lock",
        )
        saved = call(
            editor,
            "PUT",
            f"/diagrams/{diagram_id}",
            s.with_base(
                editor,
                diagram_id,
                {"editorId": "tab-contract-1", "content": {**SAMPLE_CONTENT, "name": "Renamed"}},
            ),
        )
        accepts("savedDiagram", saved, "saved diagram")
        accepts(
            "publishResult",
            call(editor, "POST", f"/diagrams/{diagram_id}/publish", {"note": "first"}),
            "publish",
        )
        accepts("diagramList", call(viewer, "GET", "/diagrams"), "viewer's list")
        accepts("diagramSummary", call(viewer, "GET", f"/diagrams/{diagram_id}/summary"), "viewer's summary")
        accepts("remoteDiagram", call(viewer, "GET", f"/diagrams/{diagram_id}"), "viewer's diagram")

    def test_asking_the_holder_to_step_out_and_what_the_lock_stream_says_about_it(self, ctx):
        call, editor, admin, s = ctx.call, ctx.editor, ctx.admin, ctx.s

        def heard(who: TestUser, editor_id: str, diagram_id: str, name: str) -> Any:
            """the first event of this name on one editor's lock stream, read off a real socket"""
            text = ""
            pattern = re.compile(rf"event: {name}\ndata: (.*)\n\n")
            deadline = time.monotonic() + 4
            with httpx.stream(
                "GET",
                f"{s.base_url}/diagrams/{diagram_id}/lock/events?editorId={editor_id}",
                headers=who.headers,
                timeout=httpx.Timeout(5.0),
            ) as res:
                chunks = res.iter_text()
                while True:
                    found = pattern.search(text)
                    if found:
                        return json.loads(found.group(1))
                    if time.monotonic() > deadline:
                        raise AssertionError(f"no {name}: {text}")
                    try:
                        text += next(chunks)
                    except StopIteration:
                        raise AssertionError(f"ended before {name}: {text}") from None

        # nobody is editing: the diagram is set aside for the one who asks
        free = s.create_diagram(editor, "Free")
        granted = call(admin, "POST", f"/diagrams/{free}/lock/poke", {"editorId": "tab-asker"})
        accepts("pokeAnswer", granted, "poke of a free diagram")
        assert granted["status"] == "granted"

        # someone is: the request goes to them
        busy = s.create_diagram(editor, "Busy")
        call(editor, "POST", f"/diagrams/{busy}/lock", {"editorId": "tab-holder"})
        sent = call(admin, "POST", f"/diagrams/{busy}/lock/poke", {"editorId": "tab-asker"})
        accepts("pokeAnswer", sent, "poke of a busy diagram")
        assert sent["status"] == "sent"

        accepts("pokeEvent", heard(editor, "tab-holder", busy, "poke"), "request to step out")

        answered = s.client.post(
            f"/diagrams/{busy}/lock/pokes/{sent['pokeId']}/answer",
            headers=editor.headers,
            json={"editorId": "tab-holder", "accept": False},
        )
        assert answered.status_code == 204
        accepts("pokeResultEvent", heard(admin, "tab-asker", busy, "poke-result"), "answer to a request")

    def test_share_links_a_public_share_lint_and_drift(self, ctx):
        call, editor, s = ctx.call, ctx.editor, ctx.s
        diagram_id = ctx.diagram_id
        link = call(editor, "POST", f"/diagrams/{diagram_id}/share-links", {"access": "anyone", "live": True})
        accepts("shareLinkWithToken", link, "new share link")
        accepts("array(shareLink)", call(editor, "GET", f"/diagrams/{diagram_id}/share-links"), "share links")
        accepts(
            "shareLink",
            call(editor, "PATCH", f"/diagrams/{diagram_id}/share-links/{link['id']}", {"live": False}),
            "updated share link",
        )
        regenerated = call(editor, "POST", f"/diagrams/{diagram_id}/share-links/{link['id']}/regenerate")
        accepts("shareLinkWithToken", regenerated, "regenerated share link")
        token = regenerated["token"]
        shared = s.client.get(f"/s/{token}")
        assert shared.status_code == 200
        accepts("publicShare", shared.json(), "public share")

        accepts("lintConfig", call(editor, "GET", f"/diagrams/{diagram_id}/lint-config"), "lint config")
        accepts(
            "lintConfig",
            call(
                editor,
                "PUT",
                f"/diagrams/{diagram_id}/lint-config",
                {
                    "config": {
                        "rules": {"naming-case": {"enabled": False}},
                        "naming": {"style": "snake_case"},
                    }
                },
            ),
            "saved lint config",
        )
        accepts("driftOverview", call(editor, "GET", f"/diagrams/{diagram_id}/drift"), "drift overview, none set")
        accepts(
            "driftSettings",
            call(
                editor,
                "PUT",
                f"/diagrams/{diagram_id}/drift",
                {
                    "connectionId": None,
                    "schemas": ["public"],
                    "tables": [],
                    "sourceKeys": {"tables": {}, "columns": {}},
                },
            ),
            "drift settings",
        )
        accepts("driftOverview", call(editor, "GET", f"/diagrams/{diagram_id}/drift"), "drift overview, set")
        accepts("driftDismissResult", call(editor, "POST", f"/diagrams/{diagram_id}/drift/dismiss"), "drift dismiss")

    def test_the_admin_panel_and_the_connections_list(self, ctx):
        call, admin, editor, viewer = ctx.call, ctx.admin, ctx.editor, ctx.viewer
        diagram_id, project_id = ctx.diagram_id, ctx.project_id
        accepts("page(adminUser)", call(admin, "GET", "/admin/users"), "admin users")
        accepts(
            "adminUserChange",
            call(admin, "PATCH", f"/admin/users/{editor.id}", {"isActive": True}),
            "user update",
        )
        accepts("array(adminSession)", call(admin, "GET", f"/admin/users/{editor.id}/sessions"), "user sessions")
        accepts(
            "bulkUsersResult",
            call(admin, "POST", "/admin/users/bulk", {"action": "enable", "ids": [editor.id]}),
            "bulk users",
        )
        accepts("adminStats", call(admin, "GET", "/admin/stats?tz=UTC"), "stats")
        accepts("page(adminDiagram)", call(admin, "GET", "/admin/diagrams"), "admin diagrams")
        accepts(
            "array(adminShareLink)",
            call(admin, "GET", f"/admin/diagrams/{diagram_id}/share-links"),
            "admin share links",
        )
        accepts("activityPage", call(admin, "GET", "/admin/audit"), "activity")
        accepts("page(adminProject)", call(admin, "GET", "/admin/projects"), "admin projects")
        made = call(admin, "POST", "/admin/projects", {"name": "Second"})
        accepts("adminProject", made, "new project")
        accepts(
            "adminProjectRow",
            call(admin, "PATCH", f"/admin/projects/{made['id']}", {"description": "x"}),
            "project update",
        )
        accepts("array(projectMember)", call(admin, "GET", f"/admin/projects/{project_id}/members"), "project members")
        accepts(
            "projectMember",
            call(admin, "PUT", f"/admin/projects/{project_id}/members/{viewer.id}", {"role": "viewer"}),
            "member set",
        )
        accepts("introspectCapabilities", call(editor, "GET", "/introspect/capabilities"), "capabilities")
        accepts(
            "array(savedConnection)",
            call(editor, "GET", f"/introspect/connections?projectId={project_id}"),
            "saved connections",
        )
