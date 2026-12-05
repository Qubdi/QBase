"""Port of node-reference:server/test/db-scale.test.ts, default-settings half (7 of 13 cases). The 5 'saving a diagram' cases need
other settings and are in tests/blackbox/test_db_scale_saving.py; the lock-release case is white-box in
tests/unit/test_db_scale_unit.py. Black-box.

  - the diagram list for viewers (1), the page cut (3), the indexes (2): as Node, with SQL instead of drizzle.
  - "skips the run while another process holds the lock, and runs after": a second connection holds the maintenance
    advisory lock (MAINTENANCE_LOCK = 7_155_002, db/client.ts) while the server starts; the start-up run must skip.
    Node's `left() == 1` becomes "the expired session is still there", checked after a wait (a skipped run cannot be
    told from a slow one by the stats step, which is skipped too); after the lock is released a new start removes it.
"""

from __future__ import annotations

import json
import time

import psycopg
import pytest

from helpers import SAMPLE_CONTENT, Session

MAINTENANCE_LOCK = 7_155_002


def content(tables: int) -> dict:
    return {**SAMPLE_CONTENT, "tables": [{"id": f"t{i}"} for i in range(tables)]}


@pytest.fixture(scope="module")
def viewer_world(module_session: Session):
    s = module_session
    owner = s.register_user("owner@example.com")
    viewer = s.register_user("viewer@example.com")
    first = s.create_diagram(owner, "First")
    second = s.create_diagram(owner, "Second")
    s.grant(viewer, "viewer")
    # three versions each, with a growing number of tables
    for diagram_id in (first, second):
        for tables in (1, 2, 3):
            s.client.put(
                f"/diagrams/{diagram_id}",
                headers=owner.headers,
                json=s.with_base(owner, diagram_id, {"content": content(tables)}),
            )
            s.client.post(f"/diagrams/{diagram_id}/publish", headers=owner.headers, json={})
    # a later edit nobody published yet
    s.client.put(f"/diagrams/{first}", headers=owner.headers, json=s.with_base(owner, first, {"content": content(9)}))
    return {"s": s, "viewer": viewer, "first": first, "second": second}


class TestTheDiagramListForViewersReadsTheLatestSnapshotOnly:
    def test_shows_the_newest_published_numbers_of_each_diagram_once(self, viewer_world):
        world = viewer_world
        res = world["s"].client.get("/diagrams", headers=world["viewer"].headers)
        rows = res.json()
        assert len(rows) == 2
        assert next(r for r in rows if r["id"] == world["first"])["tableCount"] == 3
        assert next(r for r in rows if r["id"] == world["second"])["tableCount"] == 3


class TestTheListOfEveryDiagramIsCutToAPageUnlessAskedOtherwise:
    @pytest.fixture
    def world(self, session: Session, db):
        admin = session.register_user("admin@example.com")
        project_id = session.project_for()
        db.execute(
            "insert into diagrams (owner_id, project_id, title, content) "
            "select %s, %s, 'd' || g, %s::jsonb from generate_series(0, 104) g",
            (admin.id, project_id, json.dumps(SAMPLE_CONTENT)),
        )
        return {"s": session, "admin": admin, "project": project_id}

    def count(self, w, query: str) -> int:
        return len(w["s"].client.get(f"/diagrams{query}", headers=w["admin"].headers).json())

    def test_returns_a_default_page_for_the_unscoped_list(self, world):
        assert self.count(world, "") == 100

    def test_returns_all_of_one_project(self, world):
        assert self.count(world, f"?projectId={world['project']}") == 105

    def test_honours_an_explicit_page_size(self, world):
        assert self.count(world, "?limit=500") == 105
        assert self.count(world, "?limit=7&offset=100") == 5


class TestTheHourlyCleanUpRunsInOneProcessAtATime:
    def test_skips_the_run_while_another_process_holds_the_lock_and_runs_after(
        self, session: Session, db, start_target, database_url
    ):
        user = session.register_user("a@example.com")
        db.execute("delete from sessions where id = 'old'")
        db.execute("insert into sessions (id, user_id, expires_at) values ('old', %s, now() - interval '1 second')", (user.id,))

        def old_left() -> bool:
            return db.execute("select count(*) from sessions where id = 'old'").fetchone()[0] == 1

        holder = psycopg.connect(database_url, autocommit=True)
        try:
            holder.execute("select pg_advisory_lock(%s::bigint)", (MAINTENANCE_LOCK,))
            # another process holds the lock: the start-up run is skipped
            with start_target(LOG_LEVEL="silent") as t:
                # the start-up run says it was skipped: wait for that, then see that nothing was cleaned
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline and "Maintenance run skipped" not in t.log.read_text():
                    time.sleep(0.1)
                assert "Maintenance run skipped" in t.log.read_text()
                assert old_left()
        finally:
            holder.execute("select pg_advisory_unlock(%s::bigint)", (MAINTENANCE_LOCK,))
            holder.close()
        # released: a start runs the clean-up
        with start_target(LOG_LEVEL="fatal"):
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and old_left():
                time.sleep(0.2)
        assert not old_left()


class TestIndexesForTheActivityFilterAndTheStatsFill:
    @staticmethod
    def definition(db, name: str) -> str:
        row = db.execute("select indexdef from pg_indexes where indexname = %s", (name,)).fetchone()
        return row[0] if row else ""

    def test_the_action_index_carries_id_so_a_filtered_cursor_page_walks_it(self, session: Session, db):
        import re

        assert re.search(
            r"\(action, at DESC( NULLS FIRST)?, id DESC( NULLS FIRST)?\)", self.definition(db, "audit_log_action_at_idx")
        )

    def test_only_snapshots_without_stats_are_in_the_pending_index(self, session: Session, db):
        import re

        assert re.search(r"\(id\) WHERE \(stat_table_count IS NULL\)", self.definition(db, "snapshots_stats_pending_idx"))

