"""Session fixtures for the spec tests: PostgreSQL, the fake QAuth, and the target server.

The target is whatever answers at QBASE_URL; without it the harness starts one itself with QBASE_START_CMD
(default: the Python server, `python -m qbase` from the repository root) and restarts it per config group, because a
black-box test cannot change a running server's settings. The same tests ran green on the Node server before it was
removed (tag `node-reference`).

Environment (all optional):
  QBASE_URL          test an already running server; config-group tests are then skipped
  QBASE_START_CMD    how to start the target (a shell command run in QBASE_START_CWD; PORT and the settings are in its env)
  QBASE_START_CWD    default: an empty temporary directory (the server reads `.env` from its working directory, and a
                     developer's own .env must not change what the tests expect)
  TEST_PG_PORT, TEST_PG_USER, TEST_PG_PASSWORD, TEST_PG_HOST   the PostgreSQL to use (default 127.0.0.1:5433 qbase/qbase)
  NODE               the node binary the fake QAuth runs on (default: `node` on PATH, then /opt/node/bin/node)
"""

from __future__ import annotations

import os
import re
import shutil
import socket
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
import psycopg
import pytest

from helpers import FakeQauth, Session

REPO = Path(__file__).resolve().parents[1]
SPEC_DIR = Path(__file__).resolve().parent / "_spec"
FIXTURES = SPEC_DIR / "fixtures"

TEST_DB = "qbase_spec"
TEST_SECRETS_KEY = "k" * 32
TEST_QAUTH_CLIENT_ID = "c_qbase_test"

# what node-reference:server/test/helpers.ts gives every test app: generous limits, every save recorded, every change published
DEFAULT_ENV = {
    "LOG_LEVEL": "silent",
    "LINT_RATE_LIMIT": "100000",
    "OUTBOUND_RATE_LIMIT": "100000",
    "AUTH_RATE_LIMIT": "100000",
    "AUTH_MAX_FAILURES": "100000",
    "AUDIT_SAVE_MINUTES": "0",
    "AUTO_PUBLISH_COALESCE_SECONDS": "0",
    # the harness talks plain http to a local port
    "COOKIE_SECURE": "false",
}

# node-reference:server/test/helpers.ts truncates exactly these between tests
TRUNCATE = (
    "truncate table audit_log, sessions, project_members, projects, diagrams, saved_connections, "
    "drift_settings, drift_reports, users restart identity cascade"
)


def _node() -> str:
    found = os.environ.get("NODE") or shutil.which("node") or "/opt/node/bin/node"
    if not Path(found).exists() and not shutil.which(found):
        raise RuntimeError("node not found: the Node server and the fake QAuth need it (set NODE)")
    return found


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _pg_parts() -> dict[str, str]:
    return {
        "host": os.environ.get("TEST_PG_HOST", "127.0.0.1"),
        "port": os.environ.get("TEST_PG_PORT", "5433"),
        "user": os.environ.get("TEST_PG_USER", "qbase"),
        "password": os.environ.get("TEST_PG_PASSWORD", "qbase"),
    }


def pg_url(database: str) -> str:
    p = _pg_parts()
    return f"postgres://{quote(p['user'])}:{quote(p['password'])}@{p['host']}:{p['port']}/{database}"


# --------------------------------------------------------------------------------------------------------------
# PostgreSQL
# --------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="session")
def database_url() -> str:
    """A fresh database on the test PostgreSQL; the target migrates it when it starts (with a Python target it is migrated
    here as well, for the tests that run the app in process)."""
    with psycopg.connect(pg_url("postgres"), autocommit=True) as admin:
        exists = admin.execute("select 1 from pg_database where datname = %s", (TEST_DB,)).fetchone()
        if not exists:
            admin.execute(f"create database {TEST_DB}")
    if os.environ.get("QBASE_START_CMD"):
        # the Python server is the target: the white-box tests that run the app in this process need the schema
        # before any target has started (the Node target migrates its own database, in its own way)
        from qbase.db.migrate import run_migrations_sync

        run_migrations_sync(pg_url(TEST_DB))
    return pg_url(TEST_DB)


@pytest.fixture
def db(database_url: str) -> Iterator[psycopg.Connection]:
    """SQL for checking what the server wrote (autocommit, so it sees the latest state)."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield conn


# --------------------------------------------------------------------------------------------------------------
# Fake QAuth
# --------------------------------------------------------------------------------------------------------------
@pytest.fixture(scope="session")
def fake_qauth() -> Iterator[FakeQauth]:
    proc = subprocess.Popen(
        [_node(), str(REPO / "tests" / "fake_qauth" / "server.mjs"), "0"],
        stdout=subprocess.PIPE,
        text=True,
        env={**os.environ, "FAKE_QAUTH_CLIENT_ID": TEST_QAUTH_CLIENT_ID},
    )
    try:
        assert proc.stdout is not None
        line = proc.stdout.readline()
        m = re.search(r"(http://\S+)", line)
        if not m:
            raise RuntimeError(f"the fake QAuth did not start: {line!r}")
        yield FakeQauth(m.group(1))
    finally:
        proc.terminate()
        proc.wait(timeout=10)


# --------------------------------------------------------------------------------------------------------------
# The target server
# --------------------------------------------------------------------------------------------------------------
class Target:
    """A started server; `base_url` is where it answers."""

    def __init__(self, base_url: str, proc: subprocess.Popen[bytes] | None, log: Path | None) -> None:
        self.base_url = base_url
        self.proc = proc
        self.log = log

    def stop(self) -> None:
        # the server runs under `sh -c` in its own process group: signal the group, or the server outlives the shell
        if self.proc and self.proc.poll() is None:
            _signal_group(self.proc, signal.SIGTERM)
            try:
                self.proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                _signal_group(self.proc, signal.SIGKILL)
                self.proc.wait()


def _signal_group(proc: subprocess.Popen[bytes], sig: int) -> None:
    try:
        os.killpg(proc.pid, sig)
    except ProcessLookupError:
        pass


def _start_cmd() -> str:
    # the code runs from the checkout (nothing is installed): src/ for qbase, the repo root for qbase.shared
    return os.environ.get("QBASE_START_CMD") or (
        f"PYTHONPATH={REPO / 'src'} {sys.executable} -m qbase"
    )


def _wait_for_answer(base_url: str, proc: subprocess.Popen[bytes], log: Path, seconds: float = 60.0) -> None:
    """Any HTTP answer from /health counts (a target with a broken database answers 503)."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"the target exited with {proc.returncode}:\n{log.read_text()[-2000:]}")
        try:
            httpx.get(f"{base_url}/health", timeout=2)
            return
        except httpx.HTTPError:
            time.sleep(0.2)
    raise RuntimeError(f"the target did not answer in {seconds}s:\n{log.read_text()[-2000:]}")


@pytest.fixture(scope="session")
def start_target(
    database_url: str, fake_qauth: FakeQauth, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Callable[..., Any]]:
    """`with start_target(**env) as target:` starts (or reuses, for the same settings) the server."""
    external = os.environ.get("QBASE_URL")
    started: dict[tuple[tuple[str, str], ...], Target] = {}
    launched = [0]  # every launch gets its own log file, extra servers included
    logs = tmp_path_factory.mktemp("target-logs")
    clean_cwd = tmp_path_factory.mktemp("target-cwd")  # no .env in it

    def _launch(env_over: dict[str, str]) -> Target:
        port = _free_port()
        env = {
            # a developer's QBASE_<NAME> variable would override the settings below (config.with_prefixed_names)
            **{k: v for k, v in os.environ.items() if not k.startswith("QBASE_")},
            **DEFAULT_ENV,
            "DATABASE_URL": database_url,
            "QAUTH_URL": fake_qauth.url,
            "QAUTH_CLIENT_ID": TEST_QAUTH_CLIENT_ID,
            "SECRETS_KEY": TEST_SECRETS_KEY,
            "HOST": "127.0.0.1",
            "PORT": str(port),
            "PATH": f"{Path(_node()).parent}{os.pathsep}{os.environ.get('PATH', '')}",
            **env_over,
        }
        cwd = os.environ.get("QBASE_START_CWD") or str(clean_cwd)
        launched[0] += 1
        log = logs / f"target-{launched[0]}.log"
        with log.open("wb") as out:
            proc = subprocess.Popen(
                _start_cmd(), shell=True, cwd=cwd, env=env, stdout=out, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
        base_url = f"http://127.0.0.1:{port}"
        try:
            _wait_for_answer(base_url, proc, log)
        except BaseException:
            Target(base_url, proc, log).stop()
            raise
        return Target(base_url, proc, log)

    @contextmanager
    def start(**env_over: str) -> Iterator[Target]:
        if external:
            if env_over:
                pytest.skip("this test needs its own server settings; QBASE_URL points at a running one")
            yield Target(external.rstrip("/"), None, None)
            return
        key = tuple(sorted(env_over.items()))
        dead = key in started and started[key].proc is not None and started[key].proc.poll() is not None
        if key not in started or dead:
            # one server at a time: a settings group replaces the previous one
            for old in started.values():
                old.stop()
            started.clear()
            started[key] = _launch(env_over)
        yield started[key]

    @contextmanager
    def extra(**env_over: str) -> Iterator[Target]:
        """A second server process next to the current one, on the same database (stopped when the block ends)."""
        if external:
            pytest.skip("this test starts a second server; QBASE_URL points at a running one")
        t = _launch(env_over)
        try:
            yield t
        finally:
            t.stop()

    start.extra = extra  # type: ignore[attr-defined]
    yield start
    for t in started.values():
        t.stop()


@pytest.fixture
def target(request: pytest.FixtureRequest, start_target: Callable[..., Any]) -> Iterator[Target]:
    """The server for this test: the default settings, or those of a `@pytest.mark.config(KEY="value")` marker."""
    marker = request.node.get_closest_marker("config")
    env = {k: str(v) for k, v in (marker.kwargs if marker else {}).items()}
    with start_target(**env) as t:
        yield t


@pytest.fixture
def base_url(target: Target) -> str:
    return target.base_url


def _fresh_session(target: Target, fake: FakeQauth, database_url: str) -> Iterator[Session]:
    """A clean slate (fake QAuth forgotten, tables truncated) and the helpers of node-reference:server/test/helpers.ts."""
    fake.reset()
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute(TRUNCATE)
        conn.execute("delete from rate_counters")
        conn.execute("delete from live_viewers")
    # the jar would send an old session cookie on its own; tests name the cookie they mean
    client = httpx.Client(base_url=target.base_url, timeout=30, follow_redirects=False)
    client.event_hooks["response"] = [lambda _r: client.cookies.clear()]
    try:
        yield Session(base_url=target.base_url, fake=fake, client=client)
    finally:
        client.close()


@pytest.fixture
def session(target: Target, fake_qauth: FakeQauth, database_url: str) -> Iterator[Session]:
    """One clean slate per test (Node's `createTestApp` in a `beforeEach`)."""
    yield from _fresh_session(target, fake_qauth, database_url)


@pytest.fixture(scope="module")
def module_session(
    request: pytest.FixtureRequest, start_target: Callable[..., Any], fake_qauth: FakeQauth, database_url: str
) -> Iterator[Session]:
    """One clean slate per test file (Node's `createTestApp` in a `beforeAll`); the file's `config` marker applies."""
    marker = request.node.get_closest_marker("config")
    env = {k: str(v) for k, v in (marker.kwargs if marker else {}).items()}
    with start_target(**env) as t:
        yield from _fresh_session(t, fake_qauth, database_url)


# --------------------------------------------------------------------------------------------------------------
# Expected failures: ported tests whose Python module does not exist yet (tests/xfail.txt)
# --------------------------------------------------------------------------------------------------------------
def _xfail_entries() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for line in (Path(__file__).parent / "xfail.txt").read_text().splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            path, phase = line.split()
            out.append((path, phase))
    return out


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    entries = _xfail_entries()
    for item in items:
        for prefix, phase in entries:
            if item.nodeid.startswith(prefix):
                item.add_marker(pytest.mark.xfail(reason=f"Python module not built yet (phase {phase})", strict=True))
                break
