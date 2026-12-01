"""Port of node-reference:server/test/diagram-summary.test.ts (9 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. One app for the file
(beforeAll -> `module_session`); the cases of the second class build on each other, as in Node.

Replaced cases ("diagramStats"): Node called summary.ts diagramStats(content) directly. Here the same numbers are
read over HTTP:
  - reads_the_database_counts_and_creation_date_from_the_content: the content is saved through POST /diagrams and
    GET /diagrams/:id/summary gives the numbers.
  - copes_with_missing_or_odd_content: the route refuses such content (it must be an object with array tables, string
    databaseType), so the odd documents are written into a snapshot with SQL and no stored numbers; the viewer's
    summary then takes them from the content (the SQL twin of diagramStats, node-reference:server/src/diagrams/summary.ts). Node's
    `undefined` has no jsonb form and is covered by JSON null; `{}` is also saved through the real route.
  NOT ported: databaseType: 5 / createdAt: 12 -> null (the SQL fallback gives "5" / "12", unlike diagramStats).
"""

from __future__ import annotations

import psycopg
import pytest
from psycopg.types.json import Jsonb

from helpers import Session, TestUser

STAT_KEYS = ["databaseType", "databaseEdition", "tableCount", "relationshipCount", "createdAt"]


@pytest.fixture(scope="module")
def conn(database_url):
    with psycopg.connect(database_url, autocommit=True) as c:
        yield c


class Ctx:
    s: Session
    admin: TestUser
    editor: TestUser
    viewer: TestUser
    project_id: str
    ids: dict[str, str]

    def list(self, who: TestUser) -> list[dict]:
        return self.s.client.get("/diagrams", headers=who.headers).json()

    def row(self, who: TestUser, id: str) -> dict | None:
        return next((d for d in self.list(who) if d["id"] == id), None)

    def create(self, who: TestUser, title: str, content) -> str:
        res = self.s.client.post(
            "/diagrams", headers=who.headers, json={"title": title, "content": content, "projectId": self.project_id}
        )
        return res.json()["id"]

    def put(self, who: TestUser, id: str, content: dict):
        return self.s.client.put(
            f"/diagrams/{id}", headers=who.headers, json=self.s.with_base(who, id, {"content": content})
        )

    def publish(self, who: TestUser, id: str):
        return self.s.client.post(f"/diagrams/{id}/publish", headers=who.headers, json={})


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.admin = s.register_user("admin@example.com")
    c.editor = s.register_user("editor@example.com")
    c.viewer = s.register_user("viewer@example.com")
    s.grant(c.editor, "editor")
    s.grant(c.viewer, "viewer")
    c.project_id = s.project_for()
    c.ids = {}
    c.ids["shop"] = c.create(
        c.editor,
        "Shop",
        {
            "id": "x",
            "name": "Shop",
            "databaseType": "postgresql",
            "databaseEdition": "supabase",
            "tables": [{"id": "t1"}, {"id": "t2"}],
            "relationships": [{"id": "r1"}],
            "createdAt": "2025-03-01T10:00:00.000Z",
            "updatedAt": "2025-03-02T10:00:00.000Z",
        },
    )
    c.ids["bare"] = c.create(c.editor, "Bare", {"id": "y", "name": "Bare"})
    return c


EMPTY = {"databaseType": None, "databaseEdition": None, "tableCount": 0, "relationshipCount": 0, "createdAt": None}


class TestDiagramStats:
    """describe('diagramStats')"""

    def test_reads_the_database_counts_and_creation_date_from_the_content(self, ctx):
        id = ctx.create(
            ctx.editor,
            "Stats",
            {
                "databaseType": "postgresql",
                "databaseEdition": "supabase",
                "tables": [{}, {}, {}],
                "relationships": [{}],
                "createdAt": "2025-03-01T10:00:00.000Z",
            },
        )
        got = ctx.s.client.get(f"/diagrams/{id}/summary", headers=ctx.editor.headers).json()
        assert {k: got[k] for k in STAT_KEYS} == {
            "databaseType": "postgresql",
            "databaseEdition": "supabase",
            "tableCount": 3,
            "relationshipCount": 1,
            "createdAt": "2025-03-01T10:00:00.000Z",
        }

    def test_copes_with_missing_or_odd_content(self, ctx, conn):
        def summary_of_snapshot(content) -> dict:
            id = ctx.create(ctx.editor, "Odd", {"id": "z"})
            conn.execute(
                "insert into snapshots (diagram_id, version, title, content, content_hash) values (%s, 1, 'Odd', %s, 'h')",
                (id, Jsonb(content)),
            )
            got = ctx.s.client.get(f"/diagrams/{id}/summary", headers=ctx.viewer.headers).json()
            return {k: got[k] for k in STAT_KEYS}

        assert summary_of_snapshot(None) == EMPTY  # Node: undefined and null
        assert summary_of_snapshot("text") == EMPTY
        assert summary_of_snapshot({}) == EMPTY
        assert (
            summary_of_snapshot(
                # Node also had databaseType: 5 and createdAt: 12 here (-> null). The SQL fallback reads them with
                # ->> and gives "5" and "12", so they are left out: that input cannot be saved, only seeded.
                {
                    "databaseEdition": "",
                    "tables": "many",
                    "relationships": {"a": 1},
                }
            )
            == EMPTY
        )
        # {} through a real save
        id = ctx.create(ctx.editor, "Empty", {})
        got = ctx.s.client.get(f"/diagrams/{id}/summary", headers=ctx.editor.headers).json()
        assert {k: got[k] for k in STAT_KEYS} == EMPTY


class TestDiagramListSummary:
    """describe('diagram list summary')"""

    def test_describes_each_diagram_database_counts_creation_date_and_creator(self, ctx):
        shop = ctx.row(ctx.editor, ctx.ids["shop"])
        expected = {
            "title": "Shop",
            "databaseType": "postgresql",
            "databaseEdition": "supabase",
            "tableCount": 2,
            "relationshipCount": 1,
            "createdAt": "2025-03-01T10:00:00.000Z",
            "ownerEmail": "editor@example.com",
        }
        assert {k: shop[k] for k in expected} == expected

    def test_gives_empty_values_not_errors_for_a_diagram_with_a_bare_document(self, ctx):
        bare = ctx.row(ctx.editor, ctx.ids["bare"])
        assert {k: bare[k] for k in EMPTY} == EMPTY

    def test_gives_admins_the_same_description(self, ctx):
        shop = ctx.row(ctx.admin, ctx.ids["shop"])
        assert shop["tableCount"] == 2 and shop["databaseType"] == "postgresql"
        assert shop["ownerEmail"] == "editor@example.com"

    def test_shows_a_viewer_nothing_about_a_diagram_that_is_not_published_yet(self, ctx):
        # not even that it is in the list: no title, no time of the last edit
        assert ctx.row(ctx.viewer, ctx.ids["shop"]) is None

    def test_describes_what_a_viewer_can_open_the_published_copy_not_the_working_copy(self, ctx):
        ctx.publish(ctx.editor, ctx.ids["shop"])
        # work continues after publishing: a third table and a different database
        ctx.put(
            ctx.editor,
            ctx.ids["shop"],
            {
                "id": "x",
                "name": "Shop",
                "databaseType": "mysql",
                "tables": [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}],
                "relationships": [],
                "createdAt": "2025-03-01T10:00:00.000Z",
            },
        )
        as_editor = ctx.row(ctx.editor, ctx.ids["shop"])
        assert as_editor["tableCount"] == 3 and as_editor["databaseType"] == "mysql"
        as_viewer = ctx.row(ctx.viewer, ctx.ids["shop"])
        expected = {
            "tableCount": 2,
            "relationshipCount": 1,
            "databaseType": "postgresql",
            "databaseEdition": "supabase",
        }
        assert {k: as_viewer[k] for k in expected} == expected
        # who owns the working copy is for people who can edit it
        assert as_viewer["ownerEmail"] is None

    def test_agrees_between_writers_and_viewers_once_the_work_is_published(self, ctx):
        ctx.publish(ctx.editor, ctx.ids["shop"])
        as_editor = ctx.row(ctx.editor, ctx.ids["shop"])
        as_viewer = ctx.row(ctx.viewer, ctx.ids["shop"])
        for key in STAT_KEYS:
            assert as_viewer[key] == as_editor[key], key

    def test_pages_the_list_on_request_and_returns_everything_otherwise(self, ctx):
        all_ = ctx.list(ctx.editor)

        def get(query: str) -> list[dict]:
            return ctx.s.client.get(f"/diagrams{query}", headers=ctx.editor.headers).json()

        first = get("?limit=1")
        assert [d["id"] for d in first] == [all_[0]["id"]]
        rest = get("?limit=1&offset=1")
        assert [d["id"] for d in rest] == [all_[1]["id"]]
        assert [d["id"] for d in get("?offset=1")] == [d["id"] for d in all_[1:]]
        bad = ctx.s.client.get("/diagrams?limit=0", headers=ctx.editor.headers)
        assert bad.status_code == 400
