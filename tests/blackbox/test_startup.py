"""Port of node-reference:server/test/startup.test.ts (5 cases), black-box.

Node called runStartupTasks(db, config, fakeLog) in process. Here each case seeds the database with SQL, starts a real
server process on it (start_target.extra() answers only once the start-up tasks have run) and reads the lines the
server printed from its output file (Target.log: console.log, console.warn and console.error all land there).

  - "says the first person ... becomes the administrator" / "says nothing once an account exists": the line is
    'the first person to sign in through QAuth becomes the administrator' on an empty database, absent otherwise.
  - "seals them when a secrets key is set": a plain webhook URL is sealed (v3:) and 'Encrypted 1 saved webhook URL(s)' is
    printed. Node used a 35-character key; any 32+ character key does the same (the harness key is used).
  - "logs a failure and still goes on": Node made the first read throw. Here a trigger on drift_settings makes the
    re-seal's UPDATE fail (raise exception, SQLSTATE P0001); the server prints 'Could not encrypt saved webhook URLs: database
    query failed (P0001)' (its safe-error text: the driver's own message is not printed, so Node's 'database is down'
    text cannot appear) and must still reach the first-administrator note and answer. The account and its rows are
    removed first, because the note is only printed on an empty server.
  - "re-seals stored secrets without complaint when there is nothing to do": no 'Could not' error line and no
    'Warning' line. (Node asserted two empty line lists; the server's own console.warn lines from configuration
    warnings would also be in the file, so the harness settings must not produce any.)
The no-secrets-key case of the old suite is dropped in the manifest (the key is required).
"""

from __future__ import annotations

import psycopg
import pytest

from helpers import Session

FIRST_ADMIN = "the first person to sign in through QAuth becomes the administrator"


@pytest.fixture
def world(session: Session, database_url: str):
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": session, "conn": conn}


def log_of(t) -> str:
    return t.log.read_text() if t.log else ""


class TestTheFirstAdministrator:
    def test_says_the_first_person_to_sign_in_through_qauth_becomes_the_administrator(self, world, start_target):
        with start_target.extra() as t:
            out = log_of(t)
        assert FIRST_ADMIN in out
        assert "Warning" not in out

    def test_says_nothing_once_an_account_exists(self, world, start_target):
        world["s"].register_user("admin@example.com")
        with start_target.extra() as t:
            out = log_of(t)
        assert "No account exists" not in out
        assert FIRST_ADMIN not in out


class TestSealingOldWebhookUrls:
    def test_seals_them_when_a_secrets_key_is_set_and_says_how_many(self, world, start_target):
        s, conn = world["s"], world["conn"]
        owner = s.register_user("owner@example.com")
        diagram = s.create_diagram(owner, "hooked")
        conn.execute(
            "insert into drift_settings (diagram_id, webhook_url) values (%s, %s)",
            (diagram, "https://hooks.example.com/token"),
        )
        with start_target.extra() as t:
            out = log_of(t)
        assert "Encrypted 1 saved webhook URL(s)" in out
        (url,) = conn.execute("select webhook_url from drift_settings").fetchone()
        assert url.startswith("v3:")

    def test_logs_a_failure_and_still_goes_on_so_the_server_starts(self, world, start_target):
        s, conn = world["s"], world["conn"]
        owner = s.register_user("owner@example.com")
        diagram = s.create_diagram(owner, "hooked")
        conn.execute(
            "insert into drift_settings (diagram_id, webhook_url) values (%s, %s)",
            (diagram, "https://hooks.example.com/token"),
        )
        conn.execute(
            "create function startup_test_fail() returns trigger language plpgsql as $$ begin "
            "raise exception 'database is down'; end $$"
        )
        conn.execute(
            "create trigger startup_test_fail before update on drift_settings "
            "for each row execute function startup_test_fail()"
        )
        try:
            # the note is only printed on an empty server: remove the account
            # A webhook row needs a diagram and a diagram needs an owner, so an empty server with a webhook to seal cannot
            # be made with the foreign keys on. They are switched off for this connection only (a session setting that
            # ends with the connection, and that no table keeps), for the one delete that has to leave the diagram behind.
            conn.execute("delete from sessions")
            conn.execute("delete from project_members")
            conn.execute("set session_replication_role = replica")
            try:
                conn.execute("delete from users")
            finally:
                conn.execute("reset session_replication_role")
            with start_target.extra() as t:
                out = log_of(t)
        finally:
            conn.execute("drop trigger startup_test_fail on drift_settings")
            conn.execute("drop function startup_test_fail()")
            # the diagram's owner is gone: take its rows out, leaving nothing that points at nobody
            conn.execute("delete from drift_settings")
            conn.execute("delete from diagrams")
        assert "Could not encrypt saved webhook URLs: database query failed (P0001)" in out
        assert "QBase server listening on" in out
        # it went on to the first-administrator note
        assert "No account exists yet" in out


def test_re_seals_stored_secrets_without_complaint_when_there_is_nothing_to_do(world, start_target):
    with start_target.extra() as t:
        out = log_of(t)
    assert "Could not" not in out
    assert "Warning" not in out
