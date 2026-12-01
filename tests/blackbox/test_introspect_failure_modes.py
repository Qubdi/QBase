"""Port of node-reference:server/test/introspect-failure-modes.test.ts (13 cases): how the introspection routes fail. 11 cases are
black-box here; the 2 that need a driver or guard error no real database produces are in
tests/unit/test_introspect_failure_modes_unit.py.

Node gave the app a scripted driver (`connectError`, `queryError`, `opened`, `closed`). Here the server reads a REAL
PostgreSQL database, the "customer database" `failure_customer` on the test cluster, through a counting proxy:
  - `script.opened` is the number of connections that reached the database, counted by the proxy;
  - `script.closed` is what is left in pg_stat_activity for the `reader` role after the answer (nothing may be).
INTROSPECT_ALLOW_HOSTS lets the loopback address through, as Node's `lookup` stub did. The cases that needed another
app (no key, another key) start a second server process on the same database (`start_target.extra`).

WEAKER (needs owner approval): "closes the connection when a query fails, and hides the driver text" - Node made the
query fail after the connection was open, with driver text holding a table name and the password. No way to do that
against a real server over HTTP, so the case uses a refused login (a wrong password): 502 connection_failed, the body
is exactly {"error": "connection_failed"} (so no driver text, no password), and nothing stays connected.
"""

from __future__ import annotations

import httpx
import psycopg
import pytest

from faults import FaultProxy
from helpers import Session

KEY = "a-long-enough-connection-key-for-the-real-config"
OTHER_KEY = "another-long-enough-connection-key-for-the-real-config"
PASSWORD = "p@ss-w0rd-SECRET"
CUSTOMER = "failure_customer"
ENV = {"CONNECTION_KEY": KEY, "INTROSPECT_ALLOW_HOSTS": "127.0.0.1"}
pytestmark = pytest.mark.config(**ENV)


class CountingProxy(FaultProxy):
    def __init__(self, host: str, port: int) -> None:
        self.count = 0
        super().__init__(host, port)

    def _pipe(self, client):  # type: ignore[override]
        self.count += 1
        super()._pipe(client)


def with_db(url: str, database: str) -> str:
    from urllib.parse import urlsplit, urlunsplit

    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + database, "", ""))


class W:
    pass


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    from urllib.parse import urlsplit

    s = module_session
    w = W()
    w.s, w.url = s, database_url
    parts = urlsplit(database_url)
    w.admin_url = with_db(database_url, "postgres")
    with psycopg.connect(w.admin_url, autocommit=True) as a:
        if not a.execute("select 1 from pg_roles where rolname = 'reader'").fetchone():
            a.execute(f"create role reader login password '{PASSWORD}'")
        a.execute(f"alter role reader password '{PASSWORD}'")
        a.execute(f"drop database if exists {CUSTOMER} with (force)")
        a.execute(f"create database {CUSTOMER}")
    w.proxy = CountingProxy(parts.hostname, parts.port)
    s.register_user("admin@example.com")
    w.editor = s.register_user("editor@example.com")
    s.grant(w.editor, "editor")
    w.project_id = s.project_for()
    saved = post(w, "/introspect/connections", {**conn(w), "name": "prod", "projectId": w.project_id})
    assert saved.status_code == 201, saved.text
    w.saved_id = saved.json()["id"]
    w.db = psycopg.connect(database_url, autocommit=True)
    yield w
    w.db.close()
    w.proxy.close()
    with psycopg.connect(w.admin_url, autocommit=True) as a:
        a.execute(f"drop database if exists {CUSTOMER} with (force)")


def conn(w, **over) -> dict:
    return {
        "dialect": "postgresql",
        "host": "127.0.0.1",
        "port": w.proxy.port,
        "database": CUSTOMER,
        "user": "reader",
        "password": PASSWORD,
        "ssl": False,
        **over,
    }


def post(w, url: str, payload: dict, client: httpx.Client | None = None):
    return (client or w.s.client).post(url, headers=w.editor.headers, json=payload)


@pytest.fixture(autouse=True)
def fresh(w):
    w.proxy.set_mode("ok")
    w.proxy.count = 0
    yield


def reader_sessions(w) -> int:
    return w.db.execute(
        "select count(*) from pg_stat_activity where usename = 'reader' and datname = %s", (CUSTOMER,)
    ).fetchone()[0]


class TestErrorsFromTheDatabase:
    def test_closes_the_connection_when_a_query_fails_and_hides_the_driver_text(self, w):
        res = post(w, "/introspect/catalog", {"connection": conn(w, password="not-the-password")})
        assert res.status_code == 502
        assert res.json() == {"error": "connection_failed"}
        for text in ("password authentication", "reader", PASSWORD, CUSTOMER):
            assert text not in res.text
        assert reader_sessions(w) == 0


class TestASavedConnectionWhosePasswordCannotBeOpened:
    def test_asks_for_the_key_when_the_server_has_none_unless_a_password_is_sent(self, w, start_target):
        with start_target.extra(INTROSPECT_ALLOW_HOSTS="127.0.0.1") as bare:
            with httpx.Client(base_url=bare.base_url, timeout=30) as client:
                res = post(w, "/introspect/catalog", {"savedConnectionId": w.saved_id}, client)
                assert res.status_code == 501
                assert res.json()["error"] == "encryption_not_configured"
                assert w.proxy.count == 0
                # a typed password does not need the key
                typed = post(w, "/introspect/catalog", {"savedConnectionId": w.saved_id, "password": PASSWORD}, client)
                assert typed.status_code == 200, typed.text
                assert w.proxy.count >= 1

    def test_says_the_key_changed_and_connects_nowhere(self, w, start_target):
        with start_target.extra(
            INTROSPECT_ALLOW_HOSTS="127.0.0.1", CONNECTION_KEY=OTHER_KEY, SECRETS_KEY=OTHER_KEY
        ) as rekeyed:
            with httpx.Client(base_url=rekeyed.base_url, timeout=30) as client:
                res = post(w, "/introspect", {"savedConnectionId": w.saved_id}, client)
        assert res.status_code == 409
        assert res.json() == {"error": "connection_key_changed"}
        assert w.proxy.count == 0

    def test_does_not_open_a_password_copied_from_another_saved_connection(self, w):
        # a second connection, pointing at another host, gets the first one's sealed password: it is bound to the
        # first connection's id
        other = post(
            w,
            "/introspect/connections",
            {**conn(w, host="127.0.0.2", password="its-own-password"), "name": "staging", "projectId": w.project_id},
        )
        assert other.status_code == 201, other.text
        (sealed,) = w.db.execute("select password_enc from saved_connections where id = %s", (w.saved_id,)).fetchone()
        w.db.execute("update saved_connections set password_enc = %s where id = %s", (sealed, other.json()["id"]))
        res = post(w, "/introspect/catalog", {"savedConnectionId": other.json()["id"]})
        assert res.status_code == 409
        assert res.json()["error"] == "connection_key_changed"
        assert w.proxy.count == 0
        # the original still works with its own sealed password
        original = post(w, "/introspect/catalog", {"savedConnectionId": w.saved_id})
        assert original.status_code == 200, original.text
        assert w.proxy.count >= 1


class TestInput:
    def test_uses_the_typed_connection_checked_as_one_when_a_body_names_both(self, w):
        # the union takes the first shape that fits; extra keys are dropped, so the typed connection is what is used
        res = post(w, "/introspect/catalog", {"connection": conn(w), "savedConnectionId": w.saved_id})
        assert res.status_code == 200, res.text
        assert w.proxy.count >= 1

    @pytest.mark.parametrize(
        ("name", "body"),
        [
            ("an unknown dialect", {"connection": {"dialect": "mysql"}}),
            ("a port out of range", {"connection": {"port": 70000}}),
            ("a blank host", {"connection": {"host": "   "}}),
            ("a saved id that is not a uuid", {"savedConnectionId": "prod"}),
            ("nothing at all", {}),
            ("too many schemas", {"connection": {}, "schemas": ["s"] * 201}),
        ],
        ids=lambda v: v if isinstance(v, str) else "",
    )
    def test_answers_400_without_connecting(self, w, name, body):
        body = dict(body)
        if "connection" in body:
            body["connection"] = conn(w, **body["connection"])
        url = "/introspect" if "schemas" in body else "/introspect/catalog"
        res = post(w, url, body)
        assert res.status_code == 400
        assert res.json()["error"] == "invalid_request"
        assert w.proxy.count == 0
