"""Port of node-reference:server/test/helpers.ts: sign people in through the fake QAuth, make projects, grants and diagrams.

All calls go over HTTP to the target (Node today, Python later); the database is only read or reset through SQL.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import httpx

TEST_QAUTH_PASSWORD = "Password-123!"

SAMPLE_CONTENT: dict[str, Any] = {
    "id": "local-1",
    "name": "Shop",
    "databaseType": "postgresql",
    "tables": [],
}


class FakeQauth:
    """Controls of tests/fake_qauth (plain HTTP calls under /__test)."""

    def __init__(self, url: str) -> None:
        self.url = url

    def call(self, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        method = "GET" if path == "seen" else "POST"
        res = httpx.request(method, f"{self.url}/__test/{path}", json=None if method == "GET" else (body or {}))
        res.raise_for_status()
        return res.json()

    def reset(self) -> None:
        self.call("reset")

    def add_person(self, email: str, password: str = TEST_QAUTH_PASSWORD, **extra: Any) -> dict[str, Any]:
        return self.call("people", {"email": email, "password": password, **extra})

    def state(self, **flags: bool) -> None:
        self.call("state", flags)

    def end_sign_ins(self, email: str) -> None:
        self.call("end-sign-ins", {"email": email})

    def set_email(self, email: str, to: str) -> None:
        self.call("set-email", {"email": email, "to": to})

    def seen(self) -> dict[str, Any]:
        return self.call("seen")


@dataclass
class TestUser:
    __test__ = False  # not a pytest class

    id: str
    email: str
    cookie: str

    @property
    def headers(self) -> dict[str, str]:
        return {"cookie": self.cookie}


@dataclass
class Session:
    """What helpers.ts keeps in module variables: the admin (first person to sign in) and the shared project."""

    base_url: str
    fake: FakeQauth
    client: httpx.Client
    admin_cookie: str | None = None
    admin_email: str | None = None
    project_id: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    # -- people ----------------------------------------------------------------------------------------------
    def register_user(self, email: str, password: str = TEST_QAUTH_PASSWORD) -> TestUser:
        """A person QAuth knows and QBase has not met: the first to sign in becomes the administrator."""
        self.fake.add_person(email, password)
        user = self.login_user(email, password)
        if self.admin_cookie is None:
            self.admin_cookie = user.cookie
            self.admin_email = email
        return user

    def login_user(self, email: str, password: str = TEST_QAUTH_PASSWORD) -> TestUser:
        res = self.client.post("/auth/login", json={"email": email, "password": password})
        if res.status_code != 200:
            raise AssertionError(f"login failed: {res.status_code} {res.text}")
        token = res.cookies.get("qbase_session")
        assert token, f"no qbase_session cookie in {res.headers.get('set-cookie')}"
        cookie = f"qbase_session={token}"
        # an account has one live session: signing the admin in again replaces the one the helpers act as
        if email == self.admin_email:
            self.admin_cookie = cookie
        return TestUser(id=res.json()["id"], email=email, cookie=cookie)

    # -- projects and grants ---------------------------------------------------------------------------------
    def project_for(self) -> str:
        if self.project_id:
            return self.project_id
        if not self.admin_cookie:
            raise AssertionError("register the admin (first user) first")
        res = self.client.post("/admin/projects", headers={"cookie": self.admin_cookie}, json={"name": "Test project"})
        if res.status_code != 201:
            raise AssertionError(f"create project failed: {res.status_code} {res.text}")
        self.project_id = res.json()["id"]
        return self.project_id

    def grant(self, user: TestUser, role: str) -> None:
        project_id = self.project_for()
        res = self.client.put(
            f"/admin/projects/{project_id}/members/{user.id}",
            headers={"cookie": self.admin_cookie or ""},
            json={"role": role},
        )
        if res.status_code != 200:
            raise AssertionError(f"grant failed: {res.status_code} {res.text}")

    def create_diagram(self, user: TestUser, title: str = "My diagram") -> str:
        project_id = self.project_for()
        if user.cookie != self.admin_cookie:
            self.grant(user, "editor")
        res = self.client.post(
            "/diagrams",
            headers=user.headers,
            json={"title": title, "content": SAMPLE_CONTENT, "projectId": project_id},
        )
        return res.json()["id"]

    def with_base(self, user: TestUser, diagram_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        """A content save names the copy it is based on; this adds the diagram's current updatedAt."""
        if "content" not in payload:
            return payload
        current = self.client.get(f"/diagrams/{diagram_id}", headers=user.headers)
        return {**payload, "baseUpdatedAt": current.json()["updatedAt"]}


def impl(module: str):
    """Import a module of the Python server inside a test, so a missing module fails that test (an expected xfail
    until its phase) instead of breaking collection of the whole file."""
    import importlib

    return importlib.import_module(module)


def assert_scales_linearly(work, small: int, large: int, *, slack: float = 3.0) -> None:
    """Runs `work(size)` at two sizes and checks the time grew about like the size, not like its square. A ratio of
    the best of three runs each holds on a slow or busy machine, where a fixed number of seconds does not."""
    import time

    def best(size: int) -> float:
        runs = []
        for _ in range(3):
            started = time.perf_counter()
            work(size)
            runs.append(time.perf_counter() - started)
        return max(min(runs), 1e-5)

    ratio = best(large) / best(small)
    limit = (large / small) * slack
    assert ratio < limit, f"{large / small:.0f}x the input took {ratio:.1f}x the time (limit {limit:.0f}x)"


def wait_for_lock_waiter(database_url: str, timeout: float = 10.0) -> None:
    """Returns once some backend of the database is waiting on a lock: a request blocked behind a test's own lock is
    then known to be blocked, which a sleep only hopes for."""
    import time

    import psycopg

    deadline = time.monotonic() + timeout
    with psycopg.connect(database_url, autocommit=True) as conn:
        while time.monotonic() < deadline:
            (waiting,) = conn.execute(
                "select count(*)::int from pg_stat_activity where datname = current_database() "
                "and wait_event_type = 'Lock' and pid <> pg_backend_pid()"
            ).fetchone()
            if waiting:
                return
            time.sleep(0.02)
    raise AssertionError("no request is waiting on a lock")
