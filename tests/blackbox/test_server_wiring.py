"""Black-box part of node-reference:server/test/server-wiring.test.ts (5 of 6 cases; the unhandled-rejection case is white-box in
tests/unit/test_server_wiring_unit.py).

Node imported server.ts with every collaborator mocked and checked the order and arguments of the calls. A real process
shows the same wiring only through what it does, so each case checks the effect:
  - "starts in order": by the time the server answers, the migrations are applied (every table exists), a plain webhook
    URL has been sealed by the start-up tasks BEFORE the 'listening' line, the events bridge is listening
    (a backend running 'LISTEN qubdi_events') and the first maintenance pass has run (an expired rate_counters row is gone).
    WEAKER: the argument checks (migration connection max 2 and lock timeout 10 s, pool size from DB_POOL_MAX, statement
    timeout, listen host and port) are not observable from outside and are not asserted. Needs owner approval.
  - "relays events through the app pool's pg_notify": a LISTEN on qubdi_events from SQL receives a message when the server
    publishes a diagram.
  - "stops on SIGTERM": SIGTERM to the process tree (the target is started through a shell and tsx): the server prints
    'SIGTERM received, shutting down', exits, and its LISTEN connection is gone. WEAKER: the order (maintenance and app
    together, then events, then pool) is not observable; the unit tests of shutdown (tests/unit/test_shutdown.py) hold it.
  - "shuts down once however many signals arrive": SIGTERM then SIGINT at once: one 'shutting down' line, the process ends.
  - "prints a bad setting and exits 1 before anything is started": PORT=abc: the process exits 1, prints the setting
    problem, never prints 'listening'.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import time
from pathlib import Path

import psycopg
import pytest

from conftest import DEFAULT_ENV, TEST_QAUTH_CLIENT_ID, TEST_SECRETS_KEY, _node, _start_cmd
from helpers import Session


def descendants(pid: int) -> list[int]:
    found = [pid]
    for p in found:
        try:
            for task in os.listdir(f"/proc/{p}/task"):
                with open(f"/proc/{p}/task/{task}/children") as f:
                    found += [int(x) for x in f.read().split()]
        except OSError:
            pass
    return found


def signal_tree(proc: subprocess.Popen, sig: int) -> None:
    for pid in descendants(proc.pid):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, sig)


def listeners(conn) -> int:
    return conn.execute("select count(*) from pg_stat_activity where query = 'LISTEN qubdi_events'").fetchone()[0]


def wait_for_signal_handlers(t) -> None:
    """The server answers /health right after it listens, but installs its signal handlers only after the events
    bridge and maintenance have started (server.ts): a signal sent earlier would kill the process the default way.
    run_server installs the handlers before it starts serving, and the server prints that it is listening only after the
    events bridge is up, so this line in its log is the sign that a signal is handled and the bridge's LISTEN is open."""
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and "QBase server listening on" not in (t.log.read_text() if t.log else ""):
        time.sleep(0.05)
    assert "QBase server listening on" in t.log.read_text(), "the server never said it was listening"


@pytest.fixture
def world(session: Session, database_url: str):
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": session, "conn": conn}


def test_starts_in_order_migrate_serve_with_the_started_config_then_events_and_maintenance(world, start_target):
    s, conn = world["s"], world["conn"]
    owner = s.register_user("owner@example.com")
    diagram = s.create_diagram(owner, "hooked")
    conn.execute(
        "insert into drift_settings (diagram_id, webhook_url) values (%s, %s)", (diagram, "https://hooks.example.com/t")
    )
    conn.execute("insert into rate_counters (key, count, expires_at) values ('wiring:old', 1, now() - interval '1 hour')")
    before = listeners(conn)
    with start_target.extra() as t:
        out = t.log.read_text() if t.log else ""
        # migrated: the schema the server needs is there
        tables = {r[0] for r in conn.execute("select tablename from pg_tables where schemaname = 'public'").fetchall()}
        assert {"users", "diagrams", "drift_settings", "rate_counters"} <= tables
        # the start-up tasks ran before the server listened
        assert "Encrypted 1 saved webhook URL(s)" in out
        assert out.index("Encrypted 1 saved webhook URL(s)") < out.index("QBase server listening on")
        # the events bridge listens, and maintenance ran its first pass
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and (
            listeners(conn) <= before
            or conn.execute("select count(*) from rate_counters where key = 'wiring:old'").fetchone()[0]
        ):
            time.sleep(0.1)
        assert listeners(conn) == before + 1
        assert conn.execute("select count(*) from rate_counters where key = 'wiring:old'").fetchone()[0] == 0


def test_relays_events_through_the_app_pools_pg_notify(world, database_url):
    s = world["s"]
    admin = s.register_user("admin@example.com")
    diagram = s.create_diagram(admin, "Shared")
    made = s.client.post(f"/diagrams/{diagram}/share-links", headers=admin.headers, json={"live": True})
    assert made.status_code == 201
    with psycopg.connect(database_url, autocommit=True) as listener:
        listener.execute("LISTEN qubdi_events")
        published = s.client.post(f"/diagrams/{diagram}/publish", headers=admin.headers, json={})
        assert published.status_code in (200, 201)
        got = []
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and not got:
            got = list(listener.notifies(timeout=1, stop_after=1))
        assert got and got[0].channel == "qubdi_events"


def test_stops_on_sigterm_and_closes_what_it_opened(world, start_target):
    conn = world["conn"]
    with start_target.extra() as t:
        wait_for_signal_handlers(t)
        n = listeners(conn)
        assert t.proc is not None
        signal_tree(t.proc, signal.SIGTERM)
        t.proc.wait(timeout=15)
        out = t.log.read_text()
    assert "SIGTERM received, shutting down" in out
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and listeners(conn) >= n:
        time.sleep(0.1)
    assert listeners(conn) == n - 1
    # it is the only record of how the process ended that the tree gives; a clean close prints no failure
    assert "Shutdown failed" not in out


def test_shuts_down_once_however_many_signals_arrive(world, start_target):
    with start_target.extra() as t:
        wait_for_signal_handlers(t)
        assert t.proc is not None
        # the server itself (the deepest process), not the tsx wrapper that relays signals and may exit first
        leaf = descendants(t.proc.pid)[-1]
        os.kill(leaf, signal.SIGTERM)
        with contextlib.suppress(ProcessLookupError):
            os.kill(leaf, signal.SIGINT)
        t.proc.wait(timeout=15)
        out = t.log.read_text()
    assert out.count("received, shutting down") == 1


def test_prints_a_bad_setting_and_exits_1_before_anything_is_started(world, fake_qauth, database_url, tmp_path):
    env = {
        **os.environ,
        **DEFAULT_ENV,
        "DATABASE_URL": database_url,
        "QAUTH_URL": fake_qauth.url,
        "QAUTH_CLIENT_ID": TEST_QAUTH_CLIENT_ID,
        "SECRETS_KEY": TEST_SECRETS_KEY,
        "HOST": "127.0.0.1",
        "PORT": "abc",
        "PATH": f"{Path(_node()).parent}{os.pathsep}{os.environ.get('PATH', '')}",
    }
    cwd = os.environ.get("QBASE_START_CWD") or str(tmp_path)  # empty: no .env is read
    log = tmp_path / "bad.log"
    with log.open("wb") as out:
        proc = subprocess.Popen(_start_cmd(), shell=True, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT)
        try:
            code = proc.wait(timeout=60)
        finally:
            signal_tree(proc, signal.SIGKILL)
    text = log.read_text()
    assert code == 1
    assert "PORT" in text
    assert "listening" not in text
