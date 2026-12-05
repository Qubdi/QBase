"""Medium findings of the pre-launch audit that live in the Python server: the lint index checks, single-flight QAuth
refresh and its back-off, the shared snapshot future, the request deadline, and the audit row of a first sign-in."""

from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from datetime import UTC, datetime

import pytest

from helpers import impl


def run(coro):
    return asyncio.run(coro)


# --- SRV-048: the index checks are one pass, and the same answers ---------------------------------------------------------


def table(indexes):
    return {
        "key": "t",
        "name": "t",
        "columns": [{"name": "a", "primaryKey": True}, {"name": "b", "primaryKey": False}],
        "indexes": indexes,
    }


def ix(name, cols, unique=False):
    return {"name": name, "columns": cols, "unique": unique, "id": name}


def index_findings(indexes):
    lint = impl("qbase.shared.lint")
    out = []
    lint._index_rules(table(indexes), lambda rule, key, target, msg, params, fix=None: out.append((rule, key, params)))
    return out


class TestIndexRules:
    def test_a_duplicate_a_pk_copy_a_unique_twin_and_a_covered_index(self):
        found = index_findings(
            [
                ix("a1", ["x"]),
                ix("a2", ["x"]),  # duplicate of a1
                ix("pk_copy", ["a"]),  # repeats the primary key
                ix("u1", ["y"], unique=True),
                ix("p1", ["y"]),  # a unique twin makes it redundant
                ix("short", ["z"]),
                ix("long", ["z", "w"]),  # `short` is the start of this
            ]
        )
        by_rule = {(rule, params["index"]) for rule, _key, params in found}
        assert ("duplicate-index", "a2") in by_rule
        assert ("duplicate-index", "pk_copy") in by_rule
        assert ("duplicate-index", "p1") in by_rule
        assert ("overlapping-index", "short") in by_rule
        assert not any(i == "a1" or i == "long" for _r, i in by_rule)

    def test_thousands_of_indexes_take_well_under_a_second(self):
        many = [ix(f"i{n}", [f"c{n}", f"d{n}"]) for n in range(6000)]
        started = time.perf_counter()
        index_findings(many)
        assert time.perf_counter() - started < 1.5


# --- SRV-050: a field without nullable, primaryKey or unique is described, not a KeyError ---------------------------------


def test_a_sparse_field_gets_defaults():
    desc = impl("qbase.shared.schema_desc").diagram_to_desc(
        {
            "tables": [
                {
                    "id": "t",
                    "name": "t",
                    "fields": [{"id": "f", "name": "id", "type": {"name": "integer"}}],
                    "indexes": [{"id": "i", "name": "ix", "fieldIds": ["f"]}],
                }
            ]
        }
    )
    column = desc["tables"][0]["columns"][0]
    assert (column["nullable"], column["primaryKey"], column["unique"]) == (True, False, False)
    assert desc["tables"][0]["indexes"][0]["unique"] is False


# --- SRV-049: relationships of one name are matched without rescanning ----------------------------------------------------


def test_reconcile_matches_changed_relationships_by_name():
    reconcile = impl("qbase.shared.reconcile")
    cols = [{"name": "id", "type": "integer", "nullable": False, "primaryKey": True, "unique": False}]

    def desc(rels):
        return {
            "tables": [
                {"key": k, "schema": "", "name": k, "isView": False, "comment": None, "columns": cols, "indexes": []}
                for k in ("a", "b", "c")
            ],
            "relationships": rels,
        }

    def rel(to):
        return {"name": "fk", "fromTable": "a", "fromColumns": ["id"], "toTable": to, "toColumns": ["id"]}

    out = reconcile.reconcile(desc([rel("b")]), desc([rel("c")]))
    assert [c["kind"] for c in out["changes"] if c["kind"].startswith("relationship")] == ["relationship_changed"]


# --- SRV-051, SRV-053: QAuth refresh is single-flight per session, and backs off when QAuth is down -----------------------


class SessionDb:
    def __init__(self):
        self.row = {"sealed": None, "checked": None}
        self.updates = 0

    async def fetchrow(self, sql, params=None):
        return dict(self.row)

    async def execute(self, sql, params=None):
        self.updates += 1
        self.row["checked"] = datetime.now(UTC)

    @asynccontextmanager
    async def transaction(self):
        yield self


class Qauth:
    def __init__(self, error=None, delay=0.05):
        self.calls, self.error, self.delay = 0, error, delay

    async def refresh(self, token, ip=None):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if self.error:
            raise self.error
        return {"refreshToken": None}


@pytest.fixture
def session():
    mod = impl("qbase.auth.qauth_session")
    config = type("C", (), {"secrets_key": "k" * 32})()
    db = SessionDb()
    db.row["sealed"] = mod.seal_refresh(config.secrets_key, "rt")
    return mod, config, db


def test_parallel_requests_refresh_once(session):
    mod, config, db = session
    qauth = Qauth()

    async def go():
        return await asyncio.gather(*(mod.qauth_session_alive(db, config, qauth, "tok") for _ in range(8)))

    assert run(go()) == [True] * 8
    assert qauth.calls == 1


def test_an_unreachable_qauth_is_not_asked_again_at_once(session):
    mod, config, db = session
    down = Qauth(error=impl("qbase.auth.qauth").QauthError(0, "unreachable"))

    async def go():
        first = await mod.qauth_session_alive(db, config, down, "tok")
        second = await mod.qauth_session_alive(db, config, down, "tok")
        return first, second

    assert run(go()) == (True, True)
    assert down.calls == 1


# --- SRV-052: a cancelled viewer does not cancel the read the others share ------------------------------------------------


def test_cancelling_one_viewer_leaves_the_shared_read_alone():
    cache_mod = impl("qbase.share.snapshot_cache")
    bus = impl("qbase.events").EventBus()

    async def slow(_db, _id):
        await asyncio.sleep(0.05)
        return {"version": 3}

    async def go():
        cache = cache_mod.create_snapshot_cache(None, latest_snapshot=slow, latest_snapshot_meta=slow, bus=bus)
        first = asyncio.ensure_future(cache.get("d"))
        second = asyncio.ensure_future(cache.get("d"))
        await asyncio.sleep(0.01)
        first.cancel()
        assert (await second) == {"version": 3}
        cache.close()

    run(go())


# --- SRV-054: a body that does not arrive in time is a 408 -----------------------------------------------------------------


def test_a_trickling_body_times_out_but_a_finished_one_is_not_timed():
    body = impl("qbase.lib.body_limit")

    async def go():
        async def never():
            await asyncio.sleep(10)

        with pytest.raises(body.RequestTimeout):
            await body.with_deadline(never, 0.05)()

        async def done():
            return {"type": "http.request", "body": b"", "more_body": False}

        receive = body.with_deadline(done, 0.05)
        await receive()
        await asyncio.sleep(0.08)
        # after the body is in, reads (the disconnect watch) are not timed
        assert (await receive())["type"] == "http.request"

    run(go())


# --- SEC-050: a person made by first sign-in leaves a user.create row ------------------------------------------------------


def test_first_sign_in_audits_the_account_it_creates():
    from test_admin_email_unit import FakeDb, person

    class Recording(FakeDb):
        pass

    db = Recording()
    rows = []
    original = impl("qbase.auth.qauth_session").audit

    async def spy(tx, **kw):
        rows.append(kw)

    mod = impl("qbase.auth.qauth_session")
    mod.audit = spy
    try:
        run(mod.account_for_person(db, person(1, "a@b.test"), ""))
    finally:
        mod.audit = original
    assert rows[0]["action"] == "user.create"
    assert rows[0]["meta"]["isAdmin"] is True
