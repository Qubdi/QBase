"""Port of node-reference:server/test/introspect-routes.test.ts (45 cases). Black-box.

Node gave the app a fake driver (`fakeFactory`: records each call's params and resolved address, whether it was closed,
and can fail) and a fake DNS lookup. Here the server reads a REAL PostgreSQL database, "shop" on the test cluster (tables
a, b, c with the foreign keys b_a and c_a, a role `reader` with SELECT only), through a counting proxy
(127.0.0.1:<proxy.port>); the second part uses the sample database of introspect-pg-fixture.ts directly.

  - `conn()` is Node's connection with the public host 93.184.216.34: it is used where nothing connects (saving,
    editing, validation, refused targets). `real()` is the same connection pointed at the proxy (127.0.0.1, ssl off);
    INTROSPECT_ALLOW_HOSTS=127.0.0.1 on the main server lets it through, as Node's fake lookup did for a public name.
  - "calls.length" (connections that were opened) is the proxy's connection count; "closed afterwards" is the absence of
    sessions of `reader` in pg_stat_activity.
  - a failing driver is a wrong password (502 connection_failed); the request log is read from the server's output file.
  - cases that need other settings run a second server process on the same database (`start_target.extra`): no
    allow-list (SSRF), an allow-list range, no CONNECTION_KEY, OUTBOUND_RATE_LIMIT=2, LOG_LEVEL=warn. Sessions and rate
    counters are in the database, so the same cookies work there; the counters are cleared before such a server is used
    (Node's createTestApp did that for every new app).

Differences from Node, case by case:
  - "fills in the default port per dialect": Node looked at the port the driver was called with; the port is not
    observable over HTTP, so the saved-connection answer (which fills in the same default) is checked. WEAKER.
  - "encrypts the connection unless the caller opts out": the driver's ssl flag is seen through the database, which
    speaks no TLS: a request without ssl must fail (502) and one with ssl false must work.
  - "never echoes the password, even when the driver error contains it": the real driver's error does not contain the
    password, so the check is the fixed answer {"error": "connection_failed"} for a wrong password. WEAKER.
  - "writes a connection failure to the log, without the password": same: the driver text kept in the log is the real
    "password authentication failed", not a text that holds the password. WEAKER.
  - "connects to the vetted address, not the name": a host name that resolves to a public address cannot be had without
    DNS; the case checks a name that resolves to an allow-listed address ("localhost") connects. WEAKER.
  - "blocks a hostname that resolves to a private address": the name is "localhost" (resolves to 127.0.0.1) instead of
    Node's fake evil.example.com -> 10.0.0.8; "audits each read": the refused host is the literal 10.0.0.8.
  - the saved connection used by the "prod replica" cases points at the proxy (host 127.0.0.1) instead of the public host,
    since those cases open it.
  - "lets an administrator allow-list a private target": the range is 127.0.0.0/8 (the only private target that can be
    reached here); another private address (192.168.1.1) must stay blocked.
  - the e2e cases use the cluster's own login (TEST_PG_*) at 127.0.0.1; ::1 is not allow-listed.
"""

from __future__ import annotations

import json
import re
import threading
import time
from urllib.parse import unquote, urlsplit, urlunsplit

import httpx
import psycopg
import pytest

import crypto_box_node as box
from faults import FaultProxy
from helpers import Session, TestUser

KEY = "a-long-enough-connection-key-for-the-real-config"
pytestmark = pytest.mark.config(CONNECTION_KEY=KEY, INTROSPECT_ALLOW_HOSTS="127.0.0.1")

SECRET = "p@ss-w0rd-SECRET"
SHOP = "shop"
SAMPLE_DB = "qbase_sample"
ZERO = "00000000-0000-4000-8000-000000000000"

SHOP_SQL = """
create table public.a (id integer primary key);
create table public.b (id integer primary key, a_id integer, constraint b_a foreign key (a_id) references public.a (id));
create table public.c (id integer primary key, a_id integer, constraint c_a foreign key (a_id) references public.a (id));
grant usage on schema public to reader;
grant select on all tables in schema public to reader;
"""

# node-reference:server/test/introspect-pg-fixture.ts
SAMPLE_DDL = """
CREATE SCHEMA shop;
CREATE TYPE shop.order_status AS ENUM ('new', 'paid', 'shipped');

CREATE TABLE public.customers (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email       varchar(120) NOT NULL,
    full_name   text,
    balance     numeric(10,2) NOT NULL DEFAULT 0,
    tags        integer[],
    created_at  timestamp(3) without time zone NOT NULL DEFAULT now(),
    CONSTRAINT customers_email_key UNIQUE (email)
);
COMMENT ON TABLE public.customers IS 'People who buy things';
COMMENT ON COLUMN public.customers.email IS 'Login email';

CREATE TABLE shop.orders (
    id           serial PRIMARY KEY,
    customer_id  bigint NOT NULL,
    status       shop.order_status NOT NULL DEFAULT 'new',
    placed_at    timestamptz NOT NULL DEFAULT now(),
    note         char(8),
    CONSTRAINT orders_customer_fk FOREIGN KEY (customer_id)
        REFERENCES public.customers (id) ON DELETE CASCADE ON UPDATE SET NULL
);
CREATE INDEX orders_placed_idx ON shop.orders (placed_at DESC);
CREATE INDEX customers_email_lower_idx ON public.customers (lower(email));

CREATE TABLE shop.order_items (
    order_id  integer NOT NULL,
    line_no   smallint NOT NULL,
    sku       varchar(40) NOT NULL,
    qty       integer NOT NULL DEFAULT 1,
    PRIMARY KEY (order_id, line_no),
    CONSTRAINT items_order_fk FOREIGN KEY (order_id)
        REFERENCES shop.orders (id) ON DELETE RESTRICT
);

CREATE VIEW shop.paid_orders AS
    SELECT id, customer_id FROM shop.orders WHERE note IS NOT NULL;
"""


class CountingProxy(FaultProxy):
    """FaultProxy that counts the connections that reach the database."""

    def __init__(self, host: str, port: int) -> None:
        self.count = 0
        super().__init__(host, port)

    def _pipe(self, client):  # type: ignore[override]
        self.count += 1
        super()._pipe(client)


def with_db(url: str, database: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + database, "", ""))


class World:
    pass


def call(base: str, method: str, url: str, user: TestUser | None = None, payload: dict | None = None) -> httpx.Response:
    kw = {"json": payload} if payload is not None else {}
    return httpx.request(method, base + url, headers=user.headers if user else {}, timeout=30, **kw)


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str, start_target):
    s = module_session
    w = World()
    w.s, w.start_target, w.base = s, start_target, s.base_url
    parts = urlsplit(database_url)
    w.pg_port = parts.port
    w.pg_user, w.pg_password = unquote(parts.username or ""), unquote(parts.password or "")
    admin_url = with_db(database_url, "postgres")
    w.admin_url = admin_url
    with psycopg.connect(admin_url, autocommit=True) as a:
        if not a.execute("select 1 from pg_roles where rolname = 'reader'").fetchone():
            a.execute(f"create role reader login password '{SECRET}'")
        a.execute(f"alter role reader password '{SECRET}'")
        for name in (SHOP, SAMPLE_DB):
            a.execute(f"drop database if exists {name} with (force)")
        a.execute(f"create database {SHOP}")
        a.execute(f"create database {SAMPLE_DB}")
    with psycopg.connect(with_db(database_url, SHOP), autocommit=True) as c:
        c.execute(SHOP_SQL)
    with psycopg.connect(with_db(database_url, SAMPLE_DB), autocommit=True) as c:
        c.execute(SAMPLE_DDL)
    w.proxy = CountingProxy(parts.hostname, parts.port)
    w.alice = s.register_user("alice@example.com")
    w.bob = s.register_user("bob@example.com")
    s.grant(w.bob, "editor")
    w.conn = psycopg.connect(database_url, autocommit=True)
    w.admin = psycopg.connect(admin_url, autocommit=True)
    yield w
    w.conn.close()
    w.admin.close()
    w.proxy.close()
    with psycopg.connect(admin_url, autocommit=True) as a:
        for name in (SHOP, SAMPLE_DB):
            a.execute(f"drop database if exists {name} with (force)")


def conn(**over) -> dict:
    """Node's conn(): a public literal host, nothing is connected to."""
    body = {
        "dialect": "postgresql",
        "host": "93.184.216.34",
        "database": "shop",
        "user": "reader",
        "password": SECRET,
        "ssl": False,
    }
    body.update(over)
    return {k: v for k, v in body.items() if v is not None}


def real(w, **over) -> dict:
    """The same connection pointed at the customer database through the counting proxy."""
    return conn(host="127.0.0.1", port=w.proxy.port, **over)


def post(w, user, url: str, payload: dict, base: str | None = None):
    return call(base or w.base, "POST", url, user, payload)


def audit_ids(w) -> set:
    return {r[0] for r in w.conn.execute("select id::text from audit_log").fetchall()}


def clear_counters(w) -> None:
    w.conn.execute("delete from rate_counters")


def box_open(enc: str, row_id: str) -> str | None:
    return box.decrypt(KEY, None, enc, row_id)


def stored(w, saved_id: str) -> dict:
    cur = w.conn.execute(
        "select project_id::text, owner_id::text, password_enc, host from saved_connections where id = %s", (saved_id,)
    )
    pid, owner, enc, host = cur.fetchone()
    return {"project_id": pid, "owner_id": owner, "password_enc": enc, "host": host, "password": box_open(enc, saved_id)}


@pytest.fixture(scope="module")
def blocked(w):
    """A second server with no allow-list: loopback and private targets are blocked (Node's default app)."""
    with w.start_target.extra(CONNECTION_KEY=KEY) as t:
        yield t


class TestIntrospectHttpLayer:
    """describe('introspect HTTP layer (fake driver)') -- the real database stands in for the fake driver"""

    def test_requires_login_for_every_endpoint(self, w):
        for method, url in [
            ("POST", "/introspect"),
            ("POST", "/introspect/catalog"),
            ("GET", "/introspect/connections"),
            ("POST", "/introspect/connections"),
            ("DELETE", f"/introspect/connections/{ZERO}"),
        ]:
            res = call(w.base, method, url, None, {})
            assert res.status_code == 401, f"{method} {url}"

    def test_keeps_inline_connections_for_people_who_may_write_in_a_project(self, w):
        viewer = w.s.register_user("inline-viewer@example.com")
        w.s.grant(viewer, "viewer")
        nobody = w.s.register_user("inline-nobody@example.com")
        before = w.proxy.count
        for who in (viewer, nobody):
            for url in ("/introspect/catalog", "/introspect"):
                res = post(w, who, url, {"connection": real(w)})
                assert res.status_code == 403, f"{who.email} {url}"
        # nothing was opened for them
        assert w.proxy.count == before
        assert post(w, w.bob, "/introspect/catalog", {"connection": real(w)}).status_code == 200
        assert post(w, w.alice, "/introspect/catalog", {"connection": real(w)}).status_code == 200

    def test_audits_each_read_of_a_database_with_its_kind_and_host_and_nothing_secret(self, w):
        ids = audit_ids(w)
        secret_conn = real(w, user="reader", database="shop")
        assert post(w, w.bob, "/introspect/catalog", {"connection": secret_conn}).status_code == 200
        assert post(w, w.bob, "/introspect", {"connection": secret_conn}).status_code == 200
        # a refused request opens nothing
        assert post(w, w.bob, "/introspect", {"connection": {**secret_conn, "host": "10.0.0.8"}}).status_code == 400
        rows = [
            r
            for r in w.conn.execute(
                "select id::text, user_id::text, meta from audit_log where action = 'introspect.run' order by at, id"
            ).fetchall()
            if r[0] not in ids
        ]
        assert [r[1] for r in rows] == [w.bob.id, w.bob.id, w.bob.id]
        assert rows[0][2] == {"dialect": "postgresql", "host": "127.0.0.1"}
        text = json.dumps([r[2] for r in rows])
        for secret in ("very-secret-account", "very-secret-db", SECRET):
            assert secret not in text

    def test_returns_the_catalog_and_closes_the_connection_afterwards(self, w):
        before = w.proxy.count
        res = post(w, w.alice, "/introspect/catalog", {"connection": real(w)})
        assert res.status_code == 200
        assert res.json() == {
            "dialect": "postgresql",
            "database": "shop",
            "schemas": [{"schema": "public", "tables": ["a", "b", "c"], "views": []}],
        }
        assert w.proxy.count > before
        deadline = time.monotonic() + 5
        open_sessions = 1
        while time.monotonic() < deadline:
            open_sessions = w.admin.execute(
                "select count(*) from pg_stat_activity where datname = %s and usename = 'reader'", (SHOP,)
            ).fetchone()[0]
            if open_sessions == 0:
                break
            time.sleep(0.1)
        assert open_sessions == 0

    def test_fills_in_the_default_port_per_dialect(self, w):
        # WEAKER than Node (the driver's port is not visible): the saved-connection answer fills in the same default
        project = w.s.project_for()

        def saved_port(name: str, **over) -> int:
            res = post(w, w.alice, "/introspect/connections", {**conn(**over), "name": name, "projectId": project})
            assert res.status_code == 201, res.text
            return res.json()["port"]

        try:
            assert saved_port("port-pg") == 5432
            assert saved_port("port-mssql", dialect="sqlserver") == 1433
            assert saved_port("port-explicit", port=6543) == 6543
        finally:
            # Node saved nothing here, and "stores nothing" counts the table later
            w.conn.execute(
                "delete from saved_connections where name in ('port-pg', 'port-mssql', 'port-explicit')"
            )

    def test_encrypts_the_connection_unless_the_caller_opts_out(self, w):
        bare = real(w)
        del bare["ssl"]
        # the default is on, and the database speaks no TLS
        assert post(w, w.alice, "/introspect/catalog", {"connection": bare}).status_code == 502
        assert post(w, w.alice, "/introspect/catalog", {"connection": real(w, ssl=False)}).status_code == 200

    def test_returns_metadata_honouring_the_table_selection_and_dropping_dangling_foreign_keys(self, w):
        everything = post(w, w.alice, "/introspect", {"connection": real(w)})
        assert len(everything.json()["metadata"]["tables"]) == 3
        some = post(w, w.alice, "/introspect", {"connection": real(w), "tables": ["public.a", "public.b"]})
        meta = some.json()["metadata"]
        assert [t["table"] for t in meta["tables"]] == ["a", "b"]
        assert [f["foreign_key_name"] for f in meta["fk_info"]] == ["b_a"]

    def test_validates_input(self, w):
        for bad in [
            {},
            {"connection": conn(dialect="oracle")},
            {"connection": conn(host="")},
            {"connection": conn(port=70000)},
            {"connection": {k: v for k, v in conn().items() if k != "database"}},
            {"savedConnectionId": "not-a-uuid"},
        ]:
            res = post(w, w.alice, "/introspect/catalog", bad)
            assert res.status_code == 400, json.dumps(bad)

    class TestOutboundRateLimit:
        def test_shares_one_per_user_allowance_across_the_connection_routes(self, w):
            clear_counters(w)
            with w.start_target.extra(CONNECTION_KEY=KEY, INTROSPECT_ALLOW_HOSTS="127.0.0.1", OUTBOUND_RATE_LIMIT="2") as t:
                send = lambda u, url: post(w, u, url, {"connection": real(w)}, base=t.base_url)  # noqa: E731
                assert send(w.alice, "/introspect/catalog").status_code == 200
                assert send(w.alice, "/introspect").status_code == 200
                opened = w.proxy.count
                # third call, other route: same allowance
                assert send(w.alice, "/introspect/catalog").status_code == 429
                # nothing was opened for the refused call
                assert w.proxy.count == opened
                # another user is unaffected
                assert send(w.bob, "/introspect/catalog").status_code == 200

    class TestOutboundRateLimitAndCallersWhoAreNotSignedIn:
        def test_turns_them_away_with_401_and_never_counts_them_whatever_cookie_they_send(self, w):
            clear_counters(w)
            with w.start_target.extra(CONNECTION_KEY=KEY, INTROSPECT_ALLOW_HOSTS="127.0.0.1", OUTBOUND_RATE_LIMIT="2") as t:
                before = w.proxy.count

                def junk(cookie: str):
                    return httpx.post(
                        t.base_url + "/introspect/catalog",
                        headers={"cookie": f"qbase_session={cookie}"},
                        json={"connection": real(w)},
                        timeout=30,
                    )

                # more calls than the allowance: all are refused as unauthorised (not 429), and a rotating cookie
                # makes no difference
                for i in range(6):
                    assert junk("same").status_code == 401
                    assert junk(f"rotating-{i}").status_code == 401
                assert w.proxy.count == before
                # a real user's allowance is untouched
                real_call = post(w, w.alice, "/introspect/catalog", {"connection": real(w)}, base=t.base_url)
                assert real_call.status_code == 200

    class TestCredentialsAreUsedForTheRequestOnly:
        def test_stores_nothing_when_a_connection_is_used_without_saving(self, w):
            post(w, w.alice, "/introspect", {"connection": real(w)})
            assert w.conn.execute("select count(*) from saved_connections").fetchone()[0] == 0

        def test_never_echoes_the_password_even_when_the_driver_error_contains_it(self, w):
            # WEAKER than Node: the real driver's error does not carry the password
            wrong = SECRET + "-wrong"
            res = post(w, w.alice, "/introspect/catalog", {"connection": real(w, password=wrong)})
            assert res.status_code == 502
            # the code only: no driver text, so nothing to tell refused from timed out from a wrong password
            assert res.json() == {"error": "connection_failed"}
            assert wrong not in res.text
            assert SECRET not in res.text
            assert "authentication" not in res.text

    class TestFailuresAreLogged:
        def test_writes_a_connection_failure_to_the_log_without_the_password(self, w):
            # WEAKER than Node: the driver text is the real "password authentication failed"
            wrong = SECRET + "-wrong"
            with w.start_target.extra(
                CONNECTION_KEY=KEY, INTROSPECT_ALLOW_HOSTS="127.0.0.1", LOG_LEVEL="warn"
            ) as t:
                res = post(w, w.bob, "/introspect/catalog", {"connection": real(w, password=wrong)}, base=t.base_url)
                assert res.status_code == 502
                log = ""
                for _ in range(100):  # the log line is written after the answer is sent
                    log = t.log.read_text() if t.log else ""
                    if "introspection connection failed" in log:
                        break
                    time.sleep(0.05)
            assert "introspection connection failed" in log
            # the driver's text is kept here, since the caller is not told it
            assert "authentication failed" in log
            assert wrong not in log
            assert SECRET not in log

    class TestSsrfProtection:
        def test_blocks_loopback_private_link_local_and_metadata_targets_without_connecting(self, w, blocked):
            before = w.proxy.count
            for host in ["127.0.0.1", "localhost", "10.1.2.3", "192.168.0.5", "169.254.169.254", "[::1]", "::1", "fd00::1", "0.0.0.0"]:
                res = post(w, w.alice, "/introspect/catalog", {"connection": conn(host=host, port=w.proxy.port)}, base=blocked.base_url)
                assert res.status_code == 400, host
                # no message: not the address class, and not the host back
                assert res.json() == {"error": "target_blocked"}, host
            assert w.proxy.count == before

        def test_blocks_a_hostname_that_resolves_to_a_private_address(self, w, blocked):
            before = w.proxy.count
            res = post(w, w.alice, "/introspect/catalog", {"connection": conn(host="localhost", port=w.proxy.port)}, base=blocked.base_url)
            assert res.status_code == 400
            assert res.json() == {"error": "target_blocked"}
            assert not re.search(r"private|loopback|resolve", res.text)
            assert w.proxy.count == before

        def test_connects_to_the_vetted_address_not_the_name(self, w):
            # WEAKER than Node (the address the driver was given is not visible): a name that resolves to the
            # allow-listed address connects
            before = w.proxy.count
            res = post(w, w.alice, "/introspect/catalog", {"connection": conn(host="localhost", port=w.proxy.port)})
            assert res.status_code == 200
            assert w.proxy.count > before

        def test_applies_to_introspect_and_to_saved_connections_too(self, w):
            res = post(w, w.alice, "/introspect", {"connection": conn(host="10.0.0.1")})
            assert res.status_code == 400
            made = post(
                w,
                w.alice,
                "/introspect/connections",
                {**conn(host="10.0.0.1"), "name": "internal", "projectId": w.s.project_for()},
            )
            assert made.status_code == 201  # saving is allowed; using it is what is blocked
            used = post(w, w.alice, "/introspect/catalog", {"savedConnectionId": made.json()["id"]})
            assert used.status_code == 400
            assert used.json()["error"] == "target_blocked"
            call(w.base, "DELETE", f"/introspect/connections/{made.json()['id']}", w.alice)

        def test_lets_an_administrator_allow_list_a_private_target(self, w):
            with w.start_target.extra(CONNECTION_KEY=KEY, INTROSPECT_ALLOW_HOSTS="127.0.0.0/8") as t:
                ok = post(w, w.bob, "/introspect/catalog", {"connection": real(w)}, base=t.base_url)
                assert ok.status_code == 200
                other = post(w, w.bob, "/introspect/catalog", {"connection": conn(host="192.168.1.1")}, base=t.base_url)
                assert other.status_code == 400


def save_conn(w, sc, user, name, project=None, payload=None):
    return post(w, user, "/introspect/connections", {**(payload or conn()), "name": name, "projectId": project or sc.project_id})


@pytest.fixture(scope="module")
def sc(w):
    sc = World()
    sc.project_id = w.s.project_for()
    sc.carol = w.s.register_user("carol@example.com")
    w.s.grant(sc.carol, "viewer")
    sc.dave = w.s.register_user("dave@example.com")
    other = call(w.base, "POST", "/admin/projects", w.alice, {"name": "Other project"})
    sc.other_project_id = other.json()["id"]
    call(w.base, "PUT", f"/admin/projects/{sc.other_project_id}/members/{sc.dave.id}", w.alice, {"role": "editor"})
    sc.saved_id = ""
    sc.edit_id = ""
    return sc


class TestSavedConnectionsPerProject:
    """describe('saved connections (per project)'), in order over shared state"""

    def save(self, w, sc, user, name, project=None, payload=None):
        return save_conn(w, sc, user, name, project, payload)

    def list_(self, w, sc, user, project=None):
        return call(w.base, "GET", f"/introspect/connections?projectId={project or sc.project_id}", user)

    def test_refuses_to_save_when_no_encryption_key_is_configured(self, w, sc):
        with w.start_target.extra() as t:
            u = w.s.register_user("nokey@example.com")
            w.s.grant(u, "editor")
            res = post(w, u, "/introspect/connections", {**conn(), "name": "x", "projectId": sc.project_id}, base=t.base_url)
        assert res.status_code == 501
        assert res.json()["error"] == "encryption_not_configured"

    def test_requires_a_project_to_save_or_list_connections(self, w, sc):
        no_project = post(w, w.alice, "/introspect/connections", {**conn(), "name": "x"})
        assert no_project.status_code == 400
        no_list = call(w.base, "GET", "/introspect/connections", w.alice)
        assert no_list.status_code == 400

    def test_saves_a_connection_without_ever_returning_or_storing_the_plaintext_password(self, w, sc):
        res = self.save(w, sc, w.bob, "prod replica", payload=real(w))
        assert res.status_code == 201
        sc.saved_id = res.json()["id"]
        assert SECRET not in res.text
        body = res.json()
        assert body["name"] == "prod replica" and body["host"] == "127.0.0.1"
        assert body["port"] == w.proxy.port and body["user"] == "reader"

        row = stored(w, sc.saved_id)
        assert row["project_id"] == sc.project_id
        assert SECRET not in row["password_enc"]
        assert row["password"] == SECRET

        res2 = self.list_(w, sc, w.bob)
        assert SECRET not in res2.text
        assert "passwordEnc" not in res2.text
        assert "password_enc" not in res2.text
        assert sc.saved_id in [c["id"] for c in res2.json()]

    def test_shares_a_connection_with_the_admin_and_every_editor_of_the_project(self, w, sc):
        seen_by_admin = self.list_(w, sc, w.alice)
        assert sc.saved_id in [c["id"] for c in seen_by_admin.json()]
        res = post(w, w.alice, "/introspect/catalog", {"savedConnectionId": sc.saved_id})
        assert res.status_code == 200

    def test_rejects_duplicate_names_within_a_project_but_allows_them_in_another(self, w, sc):
        assert self.save(w, sc, w.bob, "prod replica").status_code == 409
        assert self.save(w, sc, sc.dave, "prod replica", sc.other_project_id).status_code == 201

    def test_introspects_through_a_saved_connection_using_the_decrypted_password(self, w, sc):
        # the database only lets the right password in, so a 200 proves the stored one was opened correctly
        res = post(w, w.bob, "/introspect", {"savedConnectionId": sc.saved_id})
        assert res.status_code == 200
        assert [t["table"] for t in res.json()["metadata"]["tables"]] == ["a", "b", "c"]

    def test_lets_a_request_override_the_saved_password_without_storing_it(self, w, sc):
        # the override reaches the database (a wrong one is refused) and the stored password is untouched
        res = post(w, w.bob, "/introspect/catalog", {"savedConnectionId": sc.saved_id, "password": "other-pass"})
        assert res.status_code == 502
        assert stored(w, sc.saved_id)["password"] == SECRET

    def test_keeps_projects_independent_other_projects_cannot_see_use_or_delete_it(self, w, sc):
        # dave only belongs to the other project
        assert self.list_(w, sc, sc.dave).status_code == 404
        assert post(w, sc.dave, "/introspect/catalog", {"savedConnectionId": sc.saved_id}).status_code == 404
        assert call(w.base, "DELETE", f"/introspect/connections/{sc.saved_id}", sc.dave).status_code == 404
        assert self.save(w, sc, sc.dave, "sneaky").status_code == 404
        own = self.list_(w, sc, sc.dave, sc.other_project_id).json()
        assert all(c["id"] != sc.saved_id for c in own)

    def test_does_not_let_viewers_list_use_save_or_delete_connections(self, w, sc):
        assert self.list_(w, sc, sc.carol).status_code == 403
        assert self.save(w, sc, sc.carol, "viewer-made").status_code == 403
        assert post(w, sc.carol, "/introspect/catalog", {"savedConnectionId": sc.saved_id}).status_code == 404
        assert call(w.base, "DELETE", f"/introspect/connections/{sc.saved_id}", sc.carol).status_code == 403

    def test_keeps_a_connection_when_the_user_who_saved_it_is_deleted(self, w, sc):
        temp = w.s.register_user("temp@example.com")
        w.s.grant(temp, "editor")
        made = self.save(w, sc, temp, "by temp")
        assert made.status_code == 201
        assert call(w.base, "DELETE", f"/admin/users/{temp.id}", w.alice).status_code == 204
        row = stored(w, made.json()["id"])
        assert row["owner_id"] is None

    def test_records_creating_changing_and_deleting_a_connection_in_the_audit_log(self, w, sc):
        make = post(w, w.bob, "/introspect/connections", {**conn(), "name": "Audited connection", "projectId": sc.project_id})
        assert make.status_code == 201
        cid = make.json()["id"]
        change = call(w.base, "PUT", f"/introspect/connections/{cid}", w.bob, {**conn(password=None), "name": "Audited connection"})
        assert change.status_code == 200
        gone = call(w.base, "DELETE", f"/introspect/connections/{cid}", w.bob)
        assert gone.status_code == 204
        rows = w.conn.execute(
            "select action, meta from audit_log where action like 'connection.%%' and user_id = %s order by at, id", (w.bob.id,)
        ).fetchall()
        mine = [r for r in rows if (r[1] or {}).get("name") == "Audited connection"]
        assert [r[0] for r in mine] == ["connection.create", "connection.update", "connection.delete"]
        for _action, meta in mine:
            assert meta == {"projectId": sc.project_id, "name": "Audited connection"}
            # never the password or host
            assert SECRET not in json.dumps(meta)

    class TestEditing:
        def edit(self, w, user, cid, payload, base=None):
            return call(base or w.base, "PUT", f"/introspect/connections/{cid}", user, payload)

        def without_password(self, **over) -> dict:
            body = {**conn(), **over}
            body.pop("password", None)
            return {k: v for k, v in body.items() if v is not None}

        def test_changes_the_settings_and_keeps_the_saved_password_when_none_is_sent(self, w, sc):
            sc.edit_id = save_conn(w, sc, w.bob, "to edit").json()["id"]
            res = self.edit(w, w.bob, sc.edit_id, self.without_password(name="renamed"))
            assert res.status_code == 200
            assert res.json()["id"] == sc.edit_id and res.json()["name"] == "renamed"
            assert SECRET not in res.text
            assert stored(w, sc.edit_id)["password"] == SECRET

        def test_needs_the_password_typed_again_to_point_the_connection_somewhere_else(self, w, sc):
            before = stored(w, sc.edit_id)["password"]
            for move in [
                {"host": "93.184.216.35"},
                {"port": 5433},
                {"dialect": "sqlserver"},
                {"database": "another_database"},
                {"user": "another_user"},
                {"ssl": True},
                {"trustServerCertificate": True},
            ]:
                res = self.edit(w, w.bob, sc.edit_id, self.without_password(name="renamed", **move))
                assert res.status_code == 400, json.dumps(move)
                assert res.json()["error"] == "password_required"
            # nothing moved, and the stored password is untouched
            row = stored(w, sc.edit_id)
            assert row["host"] == conn()["host"]
            assert row["password"] == before

            # the same host in another case, or the default port written out, is not a move
            same = self.edit(w, w.bob, sc.edit_id, self.without_password(name="renamed", host=conn()["host"].upper(), port=5432))
            assert same.status_code == 200

            # with the password it may move; the new target is checked as usual
            moved = self.edit(w, w.bob, sc.edit_id, {**conn(), "name": "renamed", "host": "93.184.216.35", "password": "typed-again"})
            assert moved.status_code == 200
            assert moved.json()["host"] == "93.184.216.35"
            # put it back for the tests that follow
            back = self.edit(w, w.bob, sc.edit_id, {**conn(), "name": "renamed", "password": SECRET})
            assert back.status_code == 200

        def test_replaces_the_password_when_a_new_one_is_sent_and_never_returns_it(self, w, sc):
            res = self.edit(w, w.bob, sc.edit_id, {**conn(), "name": "renamed", "password": "brand-new-pass"})
            assert res.status_code == 200
            assert "brand-new-pass" not in res.text
            assert stored(w, sc.edit_id)["password"] == "brand-new-pass"

        def test_fills_in_the_default_port_for_the_dialect(self, w, sc):
            res = self.edit(w, w.bob, sc.edit_id, self.without_password(name="renamed"))
            assert res.json()["port"] == 5432

        def test_rejects_a_name_another_connection_of_the_project_already_uses_but_not_its_own(self, w, sc):
            assert self.edit(w, w.bob, sc.edit_id, self.without_password(name="prod replica")).status_code == 409
            assert self.edit(w, w.bob, sc.edit_id, self.without_password(name="renamed")).status_code == 200

        def test_validates_what_it_is_given(self, w, sc):
            assert self.edit(w, w.bob, sc.edit_id, self.without_password(host="")).status_code == 400
            assert self.edit(w, w.bob, sc.edit_id, self.without_password(name="  ")).status_code == 400

        def test_is_for_the_project_editors_only(self, w, sc):
            body = self.without_password(name="renamed")
            assert self.edit(w, sc.carol, sc.edit_id, body).status_code == 403
            assert self.edit(w, sc.dave, sc.edit_id, body).status_code == 404
            assert self.edit(w, w.bob, ZERO, body).status_code == 404

        def test_needs_the_encryption_key_only_to_change_the_password(self, w, sc):
            with w.start_target.extra() as t:
                u = w.s.register_user("nokey-edit@example.com")
                w.s.grant(u, "editor")
                with_password = self.edit(w, u, sc.edit_id, {**conn(), "name": "renamed", "password": "x"}, base=t.base_url)
                assert with_password.status_code == 501
                assert with_password.json()["error"] == "encryption_not_configured"
                assert self.edit(w, u, sc.edit_id, self.without_password(name="renamed"), base=t.base_url).status_code == 200

    class TestCapabilities:
        def test_says_saved_connections_work_when_the_server_has_an_encryption_key(self, w, sc):
            res = call(w.base, "GET", "/introspect/capabilities", w.bob)
            assert res.status_code == 200
            assert res.json() == {"savedConnections": True}

        def test_says_they_do_not_when_it_has_none(self, w, sc):
            with w.start_target.extra() as t:
                u = w.s.register_user("nokey-cap@example.com")
                res = call(t.base_url, "GET", "/introspect/capabilities", u)
            assert res.json() == {"savedConnections": False}

        def test_needs_a_login(self, w, sc):
            assert call(w.base, "GET", "/introspect/capabilities").status_code == 401

    def test_deletes_a_saved_connection(self, w, sc):
        deleted = call(w.base, "DELETE", f"/introspect/connections/{sc.saved_id}", w.bob)
        assert deleted.status_code == 204
        assert post(w, w.bob, "/introspect/catalog", {"savedConnectionId": sc.saved_id}).status_code == 404

    def test_404s_for_an_unknown_saved_connection(self, w, sc):
        assert post(w, w.alice, "/introspect/catalog", {"savedConnectionId": ZERO}).status_code == 404


class TestIntrospectEndToEndAgainstTheRealSampleDatabase:
    def sample(self, w, **over) -> dict:
        return {
            "dialect": "postgresql",
            "host": "127.0.0.1",
            "port": w.pg_port,
            "database": SAMPLE_DB,
            "user": w.pg_user,
            "password": w.pg_password,
            "ssl": False,  # the sample database speaks plain TCP
            **over,
        }

    def test_is_blocked_by_default_and_works_once_the_host_is_allow_listed(self, w, blocked):
        res = post(w, w.bob, "/introspect/catalog", {"connection": self.sample(w)}, base=blocked.base_url)
        assert res.status_code == 400
        assert res.json()["error"] == "target_blocked"

    def test_lists_the_catalog_and_imports_the_selected_tables_with_their_relationships(self, w):
        cat = post(w, w.alice, "/introspect/catalog", {"connection": self.sample(w)})
        assert cat.status_code == 200
        assert [s["schema"] for s in cat.json()["schemas"]] == ["public", "shop"]
        res = post(
            w,
            w.alice,
            "/introspect",
            {"connection": self.sample(w), "schemas": ["public", "shop"], "tables": ["public.customers", "shop.orders"]},
        )
        assert res.status_code == 200
        m = res.json()["metadata"]
        assert sorted(t["table"] for t in m["tables"]) == ["customers", "orders"]
        assert len(m["fk_info"]) == 1
        assert m["fk_info"][0]["foreign_key_name"] == "orders_customer_fk"

    def test_reports_a_clear_error_for_wrong_credentials_without_leaking_the_password(self, w):
        res = post(w, w.alice, "/introspect/catalog", {"connection": self.sample(w, password="definitely-wrong-pw")})
        assert res.status_code == 502
        assert "definitely-wrong-pw" not in res.text
