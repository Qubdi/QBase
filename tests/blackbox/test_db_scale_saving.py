"""Port of node-reference:server/test/db-scale.test.ts, 'saving a diagram' half (5 of 13 cases; the others are in
tests/blackbox/test_db_scale.py and tests/unit/test_db_scale_unit.py). Black-box.

`createTestApp({ auditSaveMinutes: 60, autoPublishCoalesceSeconds: 300 })` is the file's config marker
(AUDIT_SAVE_MINUTES, AUTO_PUBLISH_COALESCE_SECONDS); the cases share one app and one diagram, in order, as in Node.
"""

from __future__ import annotations

import psycopg
import pytest

from helpers import SAMPLE_CONTENT, Session

pytestmark = pytest.mark.config(AUDIT_SAVE_MINUTES="60", AUTO_PUBLISH_COALESCE_SECONDS="300")


def content(tables: int) -> dict:
    return {**SAMPLE_CONTENT, "tables": [{"id": f"t{i}"} for i in range(tables)]}


class Ctx:
    pass


@pytest.fixture(scope="module")
def ctx(module_session: Session, database_url: str):
    c = Ctx()
    c.s = module_session
    c.owner = module_session.register_user("owner@example.com")
    c.id = module_session.create_diagram(c.owner)
    c.conn = psycopg.connect(database_url, autocommit=True)
    yield c
    c.conn.close()


def save(c: Ctx, payload: dict):
    return c.s.client.put(f"/diagrams/{c.id}", headers=c.owner.headers, json=c.s.with_base(c.owner, c.id, payload))


def audit_rows(c: Ctx, action: str) -> int:
    return c.conn.execute("select count(*) from audit_log where action = %s", (action,)).fetchone()[0]


def copies(c: Ctx) -> list[dict]:
    cur = c.conn.execute(
        "select id::text, version, content, published_at, title, content_hash from snapshots where diagram_id = %s", (c.id,)
    )
    return [dict(zip(["id", "version", "content", "published_at", "title", "content_hash"], r)) for r in cur.fetchall()]


class TestSavingADiagram:
    def test_answers_without_the_content_it_was_sent(self, ctx):
        res = save(ctx, {"content": content(1)})
        assert res.status_code == 200
        body = res.json()
        assert "content" not in body
        assert body["id"] == ctx.id and body["role"] == "owner" and body["title"] == "My diagram"
        assert body["unpublishedChanges"] is True

    def test_logs_a_run_of_saves_once_not_once_per_save(self, ctx):
        save(ctx, {"content": content(2)})
        save(ctx, {"content": content(3)})
        assert audit_rows(ctx, "diagram.update") == 1

    def test_rewrites_the_latest_auto_snapshot_while_it_is_fresh(self, ctx):
        save(ctx, {"autoPublish": True})
        assert len(copies(ctx)) == 1
        before = copies(ctx)[0]

        save(ctx, {"content": content(4)})
        save(ctx, {"content": content(5)})
        after = copies(ctx)
        assert len(after) == 1
        assert after[0]["id"] == before["id"]
        assert after[0]["version"] == 1
        assert len(after[0]["content"]["tables"]) == 5
        assert after[0]["published_at"] >= before["published_at"]
        # one publish row for the version, not one per save
        assert audit_rows(ctx, "diagram.publish") == 1

    def test_starts_a_new_snapshot_after_a_manual_one_and_when_the_last_is_old(self, ctx):
        manual = ctx.s.client.post(f"/diagrams/{ctx.id}/publish", headers=ctx.owner.headers, json={"note": "v2"})
        assert manual.json()["version"] == 2
        save(ctx, {"content": content(6)})
        assert sorted(c["version"] for c in copies(ctx)) == [1, 2, 3]

        ctx.conn.execute("update snapshots set published_at = now() - interval '1 hour' where version = 3")
        save(ctx, {"content": content(7)})
        assert sorted(c["version"] for c in copies(ctx)) == [1, 2, 3, 4]

    def test_copies_the_content_into_the_snapshot_as_the_diagram_holds_it(self, ctx):
        title, content_, content_hash = ctx.conn.execute(
            "select title, content, content_hash from diagrams where id = %s", (ctx.id,)
        ).fetchone()
        latest = sorted(copies(ctx), key=lambda c: -c["version"])[0]
        assert latest["content"] == content_
        assert latest["title"] == title
        assert latest["content_hash"] == content_hash
