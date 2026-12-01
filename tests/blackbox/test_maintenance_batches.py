"""Port of node-reference:server/test/maintenance-batches.test.ts (2 cases): the prune deletes go a batch at a time. Black-box.

Node called pruneSnapshots(db, 3, 4) and pruneDriftReports(db, 2, 5) with a small batch. The batch is fixed in the
server (PRUNE_BATCH = 5000) and the job runs when the server starts, so each case seeds more than two batches of rows
per diagram (5012), starts the server with SNAPSHOT_KEEP=3 / DRIFT_REPORT_KEEP=2 and reads the row counts back.
The return values (14, 0) become the row counts before and after; the second prune (returns 0) is a second start.
"""

from __future__ import annotations

import time

from helpers import Session

ROWS = 5012  # per diagram: over a batch of 5000, so the delete takes more than one pass


def run_maintenance(db, start_target, diagram_id: str, level: str, **env: str) -> None:
    db.execute("update diagrams set stat_content_bytes = null where id = %s", (diagram_id,))
    with start_target(LOG_LEVEL=level, **env):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            if db.execute("select stat_content_bytes from diagrams where id = %s", (diagram_id,)).fetchone()[0] is not None:
                return
            time.sleep(0.3)
    raise AssertionError("the maintenance run did not end in time")


def two_diagrams(session: Session):
    owner = session.register_user("owner@example.com")
    return session.create_diagram(owner, "A"), session.create_diagram(owner, "B")


class TestThePruneDeletesGoABatchAtATime:
    def test_removes_old_snapshots_over_several_batches_and_keeps_the_newest_of_each_diagram(
        self, session: Session, db, start_target
    ):
        a, b = two_diagrams(session)
        db.execute(
            "insert into snapshots (diagram_id, version, title, content, content_hash) "
            "select d, g, 'T', '{}'::jsonb, d::text || '-' || g from unnest(array[%s, %s]::uuid[]) d, generate_series(1, %s) g",
            (a, b, ROWS),
        )
        # keep 3 of each diagram: 2 * (ROWS - 3) rows go, in more than two batches
        run_maintenance(db, start_target, a, "silent", SNAPSHOT_KEEP="3")
        assert db.execute("select count(*) from snapshots").fetchone()[0] == 6
        for d in (a, b):
            versions = [r[0] for r in db.execute("select version from snapshots where diagram_id = %s order by 1", (d,))]
            assert versions == [ROWS - 2, ROWS - 1, ROWS]
        # a second prune removes nothing
        run_maintenance(db, start_target, a, "fatal", SNAPSHOT_KEEP="3")
        assert db.execute("select count(*) from snapshots").fetchone()[0] == 6

    def test_removes_old_drift_reports_over_several_batches_and_keeps_the_newest_of_each_diagram(
        self, session: Session, db, start_target
    ):
        a, b = two_diagrams(session)
        db.execute(
            "insert into drift_reports (diagram_id, run_at, status, trigger) "
            "select d, timestamptz '2026-01-01' + g * interval '1 minute', 'clean', 'manual' "
            "from unnest(array[%s, %s]::uuid[]) d, generate_series(1, %s) g",
            (a, b, ROWS),
        )
        run_maintenance(db, start_target, a, "silent", DRIFT_REPORT_KEEP="2")
        assert db.execute("select count(*) from drift_reports").fetchone()[0] == 4
        for d in (a, b):
            minutes = [
                r[0]
                for r in db.execute(
                    "select round(extract(epoch from run_at - timestamptz '2026-01-01') / 60)::int "
                    "from drift_reports where diagram_id = %s order by 1",
                    (d,),
                )
            ]
            assert minutes == [ROWS - 1, ROWS]
