"""Port of node-reference:server/test/maintenance.test.ts, route half (11 of 13 cases; the 2 `startMaintenance` cases are white-box
in tests/unit/test_maintenance_unit.py). Black-box.

The clean-up is not reachable over HTTP: it runs once when the server starts and then every hour (interval fixed). So
every case seeds rows with SQL, starts the server again (a settings group the harness has not just used, hence the
LOG_LEVEL values) and reads the effect back with SQL. Node passed its own `now` (2026-06-01) and the retention it wanted
to the functions; here the ages are relative to the database's now() and the retention comes from the environment
(AUDIT_RETENTION_DAYS, DRIFT_REPORT_KEEP, DEAD_LINK_KEEP_DAYS, node-reference:server/src/config.ts).

How to know a run is over: the stats step is the last one of the run (fillStoredStats), so a diagram whose stored size
was cleared is filled again exactly when everything before it is done (`run_maintenance`).

Replacements: return values (rows removed) are row effects; `result.failed == []` is "no 'Maintenance step ... failed'
line in the server's output"; the Proxy that made the sessions step throw is a BEFORE DELETE trigger on sessions that
raises 'disk full', dropped again afterwards.
Weaker: "deletes a backlog across several batches" used batch 3; the batch (5000) cannot be set, so 12,001 rows are seeded.
"""

from __future__ import annotations

import time

import pytest

from helpers import Session

BATCH = 5000


def run_maintenance(db, start_target, diagram_id: str, level: str = "silent", **env: str) -> str:
    """Starts the server (its start runs the maintenance) and waits until the run is over; returns its output."""
    db.execute("update diagrams set stat_content_bytes = null where id = %s", (diagram_id,))
    with start_target(LOG_LEVEL=level, **env) as t:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if db.execute("select stat_content_bytes from diagrams where id = %s", (diagram_id,)).fetchone()[0] is not None:
                return t.log.read_text() if t.log else ""
            time.sleep(0.2)
    raise AssertionError("the maintenance run did not end in time")


@pytest.fixture
def world(session: Session, db):
    owner = session.register_user("a@example.com")
    diagram = session.create_diagram(owner, "Maintenance")
    return {"s": session, "owner": owner, "diagram": diagram}


def ids(db, sql: str, params: tuple = ()) -> list:
    return [r[0] for r in db.execute(sql, params).fetchall()]


class TestMaintenance:
    def test_carries_on_with_the_later_steps_when_one_of_them_fails_and_says_which(self, world, db, start_target):
        owner = world["owner"]
        db.execute("delete from mfa_challenges")
        db.execute(
            "insert into mfa_challenges (id, user_id, expires_at) values ('stale', %s, now() - interval '1 day')",
            (owner.id,),
        )
        db.execute("insert into sessions (id, user_id, expires_at) values ('gone', %s, now() - interval '1 day')", (owner.id,))
        # the sessions step is the first one, and it fails
        db.execute(
            "create function qb_disk_full() returns trigger language plpgsql as $$ begin raise exception 'disk full'; end $$"
        )
        db.execute("create trigger qb_disk_full before delete on sessions for each statement execute function qb_disk_full()")
        try:
            log = run_maintenance(db, start_target, world["diagram"])
        finally:
            db.execute("drop trigger qb_disk_full on sessions")
            db.execute("drop function qb_disk_full()")
        assert 'Maintenance step "sessions" failed' in log
        assert 'Maintenance step "' not in log.replace('Maintenance step "sessions" failed', "")
        # the failed step removed nothing (result.sessions == 0)
        assert ids(db, "select id from sessions where id = 'gone'") == ["gone"]
        # a step after the failed one still ran (result.mfaChallenges == 1)
        assert ids(db, "select id from mfa_challenges") == []
        # only what kind of failure it was, never the statement or its values
        assert "delete from" not in log.lower()

    def test_reports_no_failures_when_every_step_works(self, world, db, start_target):
        log = run_maintenance(db, start_target, world["diagram"])
        assert "Maintenance step" not in log
        assert "Maintenance failed" not in log

    def test_deletes_expired_second_step_challenges_and_keeps_live_ones(self, world, db, start_target):
        s = world["s"]
        other = s.register_user("b@example.com")
        db.execute("delete from mfa_challenges")
        # one pending challenge per account, so the two belong to two people
        db.execute(
            "insert into mfa_challenges (id, user_id, expires_at) values "
            "('old', %s, now() - interval '1 day'), ('new', %s, now() + interval '1 hour')",
            (world["owner"].id, other.id),
        )
        run_maintenance(db, start_target, world["diagram"])
        assert ids(db, "select id from mfa_challenges") == ["new"]

    def test_deletes_expired_sessions_and_keeps_live_ones(self, world, db, start_target):
        db.execute(
            "insert into sessions (id, user_id, expires_at) values "
            "('expired', %s, now() - interval '1 day'), ('live', %s, now() + interval '1 hour')",
            (world["owner"].id, world["owner"].id),
        )
        run_maintenance(db, start_target, world["diagram"])
        left = ids(db, "select id from sessions where id in ('expired', 'live')")
        assert left == ["live"]

    def test_deletes_audit_rows_past_the_retention_and_keeps_newer_ones(self, world, db, start_target):
        db.execute("delete from audit_log")
        owner = world["owner"].id
        db.execute(
            "insert into audit_log (user_id, action, at) values "
            "(%s, 'user.register', now() - interval '400 days'), (%s, 'diagram.create', now() - interval '10 days')",
            (owner, owner),
        )
        run_maintenance(db, start_target, world["diagram"])
        assert ids(db, "select action from audit_log where user_id = %s order by at", (owner,)) == ["diagram.create"]

    def test_deletes_a_backlog_across_several_batches_and_counts_every_row(self, world, db, start_target):
        db.execute("delete from audit_log")
        owner = world["owner"].id
        # the batch is 5000 (AUDIT_BATCH) and cannot be set: more than two batches of old rows
        db.execute(
            "insert into audit_log (user_id, action, at) "
            "select %s, 'user.register', now() - interval '400 days' from generate_series(1, %s)",
            (owner, 2 * BATCH + 2001),
        )
        db.execute("insert into audit_log (user_id, action, at) values (%s, 'diagram.create', now() - interval '1 day')", (owner,))
        run_maintenance(db, start_target, world["diagram"])
        assert ids(db, "select count(*) from audit_log where user_id = %s", (owner,)) == [1]

    def test_keeps_every_audit_row_when_retention_is_0(self, world, db, start_target):
        owner = world["owner"].id
        db.execute("insert into audit_log (user_id, action, at) values (%s, 'user.register', now() - interval '5000 days')", (owner,))
        run_maintenance(db, start_target, world["diagram"], AUDIT_RETENTION_DAYS="0")
        assert ids(db, "select count(*) from audit_log where at < now() - interval '4000 days'") == [1]

    def test_keeps_the_newest_drift_reports_of_each_diagram_and_prunes_the_rest(self, world, db, start_target):
        s, owner = world["s"], world["owner"]
        a, b = world["diagram"], s.create_diagram(owner, "B")
        for n in (1, 2, 3, 4):
            db.execute(
                "insert into drift_reports (diagram_id, run_at, status, trigger) "
                "values (%s, now() - make_interval(days => %s), 'clean', 'manual')",
                (a, n),
            )
        db.execute(
            "insert into drift_reports (diagram_id, run_at, status, trigger) values (%s, now() - interval '1 day', 'clean', 'manual')",
            (b,),
        )
        run_maintenance(db, start_target, a, DRIFT_REPORT_KEEP="2")
        left = ids(
            db,
            "select round(extract(epoch from now() - run_at) / 86400)::int from drift_reports where diagram_id = %s order by 1",
            (a,),
        )
        assert left == [1, 2]
        assert ids(db, "select count(*) from drift_reports where diagram_id = %s", (b,)) == [1]

    def test_keeps_every_drift_report_when_the_limit_is_0(self, world, db, start_target):
        a = world["diagram"]
        db.execute(
            "insert into drift_reports (diagram_id, run_at, status, trigger) "
            "select %s, now() - make_interval(days => g), 'clean', 'manual' from generate_series(1, 4) g",
            (a,),
        )
        run_maintenance(db, start_target, a, DRIFT_REPORT_KEEP="0")
        assert ids(db, "select count(*) from drift_reports") == [4]


class TestLocksAndDeadShareLinks:
    def test_deletes_edit_locks_that_were_not_renewed(self, world, db, start_target):
        s, owner = world["s"], world["owner"]
        a, b = world["diagram"], s.create_diagram(owner, "B")
        db.execute("delete from diagram_locks")
        # one lock per diagram: a stale one on a, a live one on b
        db.execute(
            "insert into diagram_locks (diagram_id, user_id, editor_id, expires_at) values "
            "(%s, %s, 'tab', now() - interval '1 day'), (%s, %s, 'tab', now() + interval '1 minute')",
            (a, owner.id, b, owner.id),
        )
        run_maintenance(db, start_target, a)
        assert ids(db, "select diagram_id::text from diagram_locks") == [b]

    def test_deletes_links_revoked_or_expired_long_ago_and_keeps_the_rest(self, world, db, start_target):
        a = world["diagram"]

        def seed(names: dict[str, str]) -> None:
            for name, cols in names.items():
                col, _, value = cols.partition("=")
                if col:
                    db.execute(
                        f"insert into share_links (diagram_id, token_hash, {col}) values (%s, %s, {value})", (a, f"hash-{name}")
                    )
                else:
                    db.execute("insert into share_links (diagram_id, token_hash) values (%s, %s)", (a, f"hash-{name}"))

        seed(
            {
                "revoked-old": "revoked_at=now() - interval '40 days'",
                "expired-old": "expires_at=now() - interval '40 days'",
                "revoked-recent": "revoked_at=now() - interval '2 days'",
                "expired-recent": "expires_at=now() - interval '2 days'",
                "live": "",
                "future": "expires_at=now() + interval '1 day'",
            }
        )
        run_maintenance(db, start_target, a)
        assert ids(db, "select token_hash from share_links order by 1") == [
            "hash-expired-recent",
            "hash-future",
            "hash-live",
            "hash-revoked-recent",
        ]
        # a keep of 0 days keeps everything
        seed({"revoked-old": "revoked_at=now() - interval '40 days'"})
        run_maintenance(db, start_target, a, level="fatal", DEAD_LINK_KEEP_DAYS="0")
        assert "hash-revoked-old" in ids(db, "select token_hash from share_links")
