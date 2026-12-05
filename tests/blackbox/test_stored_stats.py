"""Port of node-reference:server/test/stored-stats.test.ts (13 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. The cases of the second
class build on each other through one app (module_session), as in Node.

Constants (literals, with their source):
  LINT_BODY_LIMIT = 5 * 1024 * 1024 (node-reference:server/src/lint/routes.ts)
  STATS_BATCH = 50, STATS_BATCHES_PER_RUN = 200 (node-reference:server/src/maintenance.ts)

Replacements:
  - diagramFingerprintAsync / diagramHash (lib/hash.ts): the same walk is written here as `stable_stringify` and
    compared with the content_hash and stat_content_bytes columns the server wrote for a real save.
  - computes_the_same_numbers_in_the_app_as_the_content_gives: diagramStats({...shop, tables: 'nope'}) cannot be
    saved (tables must be an array), so it is a snapshot written with SQL without stored numbers; the viewer's
    summary reads them from the content.
  - the three `describe('filling in the stats ...')` cases: fillStoredStats and runMaintenance are called directly in
    Node. Over HTTP the only way in is the maintenance run the server makes when it starts (no route, no env interval),
    so each case seeds the rows, then restarts the server (start_target with another settings group) and waits for
    the fill. The return values (10, 2, 3, 5, `failed == []`) are not observable; the effect on the rows is checked
    instead, and batch size 2 / maxBatches 1 become the server's own 50 / 200 with enough rows to hit the limit.
    Skipped when QBASE_URL points at a server that cannot be restarted.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import psycopg
import pytest
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from helpers import SAMPLE_CONTENT, Session, TestUser

LINT_BODY_LIMIT = 5 * 1024 * 1024  # node-reference:server/src/lint/routes.ts
STATS_BATCH = 50  # node-reference:server/src/maintenance.ts
STATS_BATCHES_PER_RUN = 200  # node-reference:server/src/maintenance.ts

DIAGRAM_FIXTURE = json.loads(
    (Path(__file__).resolve().parents[1] / "_spec" / "fixtures" / "postgres-diagram.json").read_text()
)

shop = {
    **SAMPLE_CONTENT,
    "databaseEdition": "supabase",
    "tables": [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}],
    "relationships": [{"id": "r1"}],
    "createdAt": "2025-03-01T10:00:00.000Z",
}


def stable_stringify(value) -> str:
    """lib/hash.ts stableStringify: compact JSON with the object keys sorted."""
    if isinstance(value, dict):
        return "{" + ",".join(f"{json.dumps(k, ensure_ascii=False)}:{stable_stringify(value[k])}" for k in sorted(value)) + "}"
    if isinstance(value, list):
        return "[" + ",".join(stable_stringify(v) for v in value) + "]"
    return json.dumps(value, ensure_ascii=False)


def fingerprint(title: str, content: dict) -> tuple[str, int]:
    """(hash, bytes) of lib/hash.ts: the top-level updatedAt is left out, the title is in."""
    rest = {k: v for k, v in content.items() if k != "updatedAt"}
    text = stable_stringify({"title": title, "content": rest}).encode()
    return hashlib.sha256(text).hexdigest(), len(text)


@pytest.fixture(scope="module")
def conn(database_url):
    with psycopg.connect(database_url, autocommit=True, row_factory=dict_row) as c:
        yield c


class Ctx:
    s: Session
    owner: TestUser
    viewer: TestUser
    id: str
    conn: psycopg.Connection

    def row(self) -> dict:
        return self.conn.execute("select * from diagrams where id = %s", (self.id,)).fetchone()

    def put(self, payload: dict):
        return self.s.client.put(
            f"/diagrams/{self.id}", headers=self.owner.headers, json=self.s.with_base(self.owner, self.id, payload)
        )

    def latest_snapshot(self) -> dict:
        return self.conn.execute(
            "select * from snapshots where diagram_id = %s order by version desc limit 1", (self.id,)
        ).fetchone()


@pytest.fixture(scope="module")
def ctx(module_session: Session, conn) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.conn = conn
    c.owner = s.register_user("owner@example.com")
    c.viewer = s.register_user("viewer@example.com")
    c.id = s.create_diagram(c.owner, "Shop")
    return c


class TestTheFingerprintOfADiagram:
    """describe('the fingerprint of a diagram')"""

    def test_hashes_as_before_and_counts_the_bytes_of_the_compact_json_it_hashed(self, ctx):
        content = {**shop, "updatedAt": "2025-03-02T00:00:00.000Z", "note": "héllo ✓"}
        res = ctx.s.client.post(
            "/diagrams", headers=ctx.owner.headers, json={"title": "Shop", "content": content, "projectId": ctx.s.project_for()}
        )
        stored = ctx.conn.execute(
            "select content_hash, stat_content_bytes from diagrams where id = %s", (res.json()["id"],)
        ).fetchone()
        hash_, bytes_ = fingerprint("Shop", content)
        assert stored["content_hash"] == hash_
        assert stored["stat_content_bytes"] == bytes_

    def test_counts_a_body_larger_than_one_flush(self, ctx):
        content = {"tables": [{"id": f"t{i}", "name": "x" * 40} for i in range(4000)]}
        res = ctx.s.client.post(
            "/diagrams", headers=ctx.owner.headers, json={"title": "T", "content": content, "projectId": ctx.s.project_for()}
        )
        assert res.status_code == 201
        stored = ctx.conn.execute(
            "select stat_content_bytes from diagrams where id = %s", (res.json()["id"],)
        ).fetchone()
        assert stored["stat_content_bytes"] == fingerprint("T", content)[1]
        assert stored["stat_content_bytes"] > 1 << 16


class TestWhatIsStoredWithADiagram:
    """describe('what is stored with a diagram')"""

    def test_has_plain_stat_columns_not_generated_ones(self, ctx):
        rows = ctx.conn.execute(
            r"""select attname, attgenerated from pg_attribute
            where attrelid = 'diagrams'::regclass and attname like 'stat\_%'"""
        ).fetchall()
        assert len(rows) == 6
        assert all(r["attgenerated"] == "" for r in rows)

    def test_writes_the_numbers_and_the_size_when_a_diagram_is_made(self, ctx):
        made = ctx.s.client.post(
            "/diagrams",
            headers=ctx.owner.headers,
            json={"title": "Made", "content": shop, "projectId": str(ctx.row()["project_id"])},
        )
        r = ctx.conn.execute("select * from diagrams where id = %s", (made.json()["id"],)).fetchone()
        expected = {
            "stat_database_type": "postgresql",
            "stat_database_edition": "supabase",
            "stat_table_count": 3,
            "stat_relationship_count": 1,
            "stat_created_at": "2025-03-01T10:00:00.000Z",
        }
        assert {k: r[k] for k in expected} == expected
        assert r["stat_content_bytes"] == fingerprint("Made", shop)[1]

    def test_rewrites_them_when_the_content_is_saved_and_keeps_them_for_a_rename(self, ctx):
        assert ctx.put({"content": {**shop, "tables": [{"id": "only"}]}}).status_code == 200
        saved = ctx.row()
        assert saved["stat_table_count"] == 1
        assert saved["stat_content_bytes"] == fingerprint("Shop", {**shop, "tables": [{"id": "only"}]})[1]
        assert ctx.put({"title": "Renamed"}).status_code == 200
        renamed = ctx.row()
        assert renamed["stat_table_count"] == 1
        assert renamed["stat_content_bytes"] == saved["stat_content_bytes"]

    def test_computes_the_same_numbers_in_the_app_as_the_content_gives(self, ctx):
        # diagramStats({...shop, tables: 'nope'}).tableCount == 0: a content that cannot be saved is seeded as a snapshot
        id = ctx.s.create_diagram(ctx.owner, "Nope")
        ctx.conn.execute(
            "insert into snapshots (diagram_id, version, title, content, content_hash) values (%s, 1, 'Nope', %s, 'h')",
            (id, Jsonb({**shop, "tables": "nope"})),
        )
        ctx.s.grant(ctx.viewer, "viewer")
        got = ctx.s.client.get(f"/diagrams/{id}/summary", headers=ctx.viewer.headers).json()
        assert got["tableCount"] == 0

    def test_copies_them_into_each_snapshot_so_the_viewer_list_reads_columns(self, ctx):
        ctx.put({"content": shop})
        ctx.s.client.post(f"/diagrams/{ctx.id}/publish", headers=ctx.owner.headers, json={})
        snap = ctx.latest_snapshot()
        expected = {"stat_database_type": "postgresql", "stat_table_count": 3, "stat_relationship_count": 1}
        assert {k: snap[k] for k in expected} == expected
        assert snap["stat_content_bytes"] == ctx.row()["stat_content_bytes"]

        # proof that the list reads the columns: a number that the content does not hold
        ctx.conn.execute("update snapshots set stat_table_count = 99 where id = %s", (snap["id"],))
        ctx.s.grant(ctx.viewer, "viewer")
        lst = ctx.s.client.get("/diagrams", headers=ctx.viewer.headers).json()
        assert next((d for d in lst if d["id"] == ctx.id), {}).get("tableCount") == 99

        # a snapshot without stored numbers is read from its content
        ctx.conn.execute(
            """update snapshots set stat_table_count = null, stat_relationship_count = null,
            stat_database_type = null, stat_content_bytes = null where id = %s""",
            (snap["id"],),
        )
        again = ctx.s.client.get("/diagrams", headers=ctx.viewer.headers).json()
        got = next(d for d in again if d["id"] == ctx.id)
        expected = {"tableCount": 3, "relationshipCount": 1, "databaseType": "postgresql"}
        assert {k: got[k] for k in expected} == expected

    def test_rewrites_a_fresh_auto_snapshot_with_the_stats_of_the_working_copy(self, ctx):
        ctx.put({"autoPublish": True})
        ctx.put({"content": {**shop, "tables": [{"id": "a"}, {"id": "b"}]}})
        snap = ctx.latest_snapshot()
        assert snap["stat_table_count"] == 2

    def test_checks_the_size_limits_against_the_stored_size_and_measures_a_row_without_one(self, ctx):
        # a diagram the linter accepts
        assert ctx.put({"content": DIAGRAM_FIXTURE["content"]}).status_code == 200

        def lint():
            return ctx.s.client.get(f"/diagrams/{ctx.id}/lint?source=working", headers=ctx.owner.headers)

        assert lint().status_code == 200
        # a stored size over the cap: refused without the content being read
        ctx.conn.execute("update diagrams set stat_content_bytes = %s where id = %s", (LINT_BODY_LIMIT + 1, ctx.id))
        refused = lint()
        assert refused.status_code == 413
        assert refused.json()["error"] == "diagram_too_large"
        # no stored size: measured from the content, which is small
        ctx.conn.execute("update diagrams set stat_content_bytes = null where id = %s", (ctx.id,))
        assert lint().status_code == 200


def restart_and_wait(start_target, done, seconds: float = 90.0, **env: str) -> None:
    """Start the server again (its start runs the maintenance, which fills the stats) and wait until `done()`."""
    with start_target(**env):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if done():
                return
            time.sleep(0.3)
        raise AssertionError("the stats were not filled in time")


class TestFillingInTheStatsOfRowsWrittenBeforeTheyWereStored:
    """describe('filling in the stats of rows written before they were stored')"""

    def _seed(self, session: Session, db) -> tuple[TestUser, list[str]]:
        owner = session.register_user("owner@example.com")
        ids = [session.create_diagram(owner, f"D{i}") for i in range(5)]
        for id in ids:
            session.client.post(f"/diagrams/{id}/publish", headers=owner.headers, json={})
        return owner, ids

    def test_works_the_numbers_out_in_batches_leaves_a_filled_row_alone_and_ends(self, session, db, start_target):
        self._seed(session, db)
        # what a migrated database looks like: diagrams without a size, snapshots without numbers
        db.execute("update diagrams set stat_content_bytes = null")
        db.execute(
            """update snapshots set stat_database_type = null, stat_database_edition = null, stat_table_count = null,
            stat_relationship_count = null, stat_created_at = null, stat_content_bytes = null"""
        )

        def filled() -> bool:
            return db.execute(
                "select count(*) from diagrams where stat_content_bytes is null"
            ).fetchone()[0] == 0 and db.execute(
                "select count(*) from snapshots where stat_table_count is null"
            ).fetchone()[0] == 0

        restart_and_wait(start_target, filled, LOG_LEVEL="silent")
        ds = db.execute("select stat_content_bytes from diagrams").fetchall()
        assert all((d[0] or 0) > 0 for d in ds)
        ss = db.execute(
            "select stat_table_count, stat_database_type, stat_content_bytes from snapshots"
        ).fetchall()
        assert len(ss) == 5
        assert all(s[0] == 0 and s[1] == "postgresql" and (s[2] or 0) > 0 for s in ss)

    def test_stops_at_the_number_of_batches_it_was_given_and_goes_on_at_the_next_run(self, session, db, start_target):
        owner, _ = self._seed(session, db)
        # one run does STATS_BATCHES_PER_RUN batches of STATS_BATCH rows, so more rows than that need a second run
        extra = STATS_BATCH * STATS_BATCHES_PER_RUN + STATS_BATCH
        db.execute(
            """insert into diagrams (owner_id, project_id, title, content)
            select %s, %s, 'G' || i, '{"tables": []}'::jsonb from generate_series(1, %s) i""",
            (owner.id, session.project_for(), extra),
        )
        db.execute("update diagrams set stat_content_bytes = null where title like 'G%%'")

        def pending() -> int:
            return db.execute("select count(*) from diagrams where stat_content_bytes is null").fetchone()[0]

        with start_target(LOG_LEVEL="silent") as t:
            # the run says when it is over: only then is "it does not go on past its batches" something to check
            deadline = time.monotonic() + 90
            while time.monotonic() < deadline and "Maintenance run finished" not in t.log.read_text():
                time.sleep(0.3)
            assert "Maintenance run finished" in t.log.read_text()
            assert pending() == STATS_BATCH
        restart_and_wait(start_target, lambda: pending() == 0, LOG_LEVEL="fatal")
        assert pending() == 0

    def test_is_a_step_of_the_hourly_maintenance(self, session, db, start_target):
        self._seed(session, db)
        db.execute("update snapshots set stat_table_count = null")

        def filled() -> bool:
            return db.execute("select count(*) from snapshots where stat_table_count is null").fetchone()[0] == 0

        restart_and_wait(start_target, filled, LOG_LEVEL="silent")
        assert db.execute("select count(*) from snapshots").fetchone()[0] == 5


class TestTheForeignKeysThatPointAtUsersHaveAnIndex:
    """describe('the foreign keys that point at users have an index')"""

    def test_finds_no_foreign_key_column_that_starts_no_index(self, session, db):
        rows = db.execute(
            """
            select c.conrelid::regclass::text as t, a.attname as col
            from pg_constraint c
            join pg_attribute a on a.attrelid = c.conrelid and a.attnum = c.conkey[1]
            where c.contype = 'f'
              and not exists (
                select 1 from pg_index i
                where i.indrelid = c.conrelid and i.indkey[0] = a.attnum
              )
            """
        ).fetchall()
        assert rows == []
