"""Port of node-reference:server/test/db-client.test.ts (3 cases). White-box: qbase_server.db.client (module not built yet).
Node-specific in the manifest: the statement timeout was an option of the Node `pg` pool. The observable behaviour (a
statement past the limit is cancelled, the connection stays usable, no limit when none or 0) is tested on the Python
database layer.

Contract chosen: `create_db(url, statement_timeout_ms=None)` returns a db with `await db.fetch(sql) -> list[dict]`
(each call on a pooled connection) and `await db.close()`. A timeout of None or 0 leaves the server's own default (0).
A cancelled statement raises psycopg.errors.QueryCanceled whose message names the "statement timeout".
"""

from __future__ import annotations

import asyncio

import psycopg

from helpers import impl


def db_client():
    return impl("qbase_server.db.client")


def run(coro):
    return asyncio.run(coro)


def test_cancels_a_statement_that_runs_past_the_limit(database_url):
    client = db_client()

    async def go():
        db = client.create_db(database_url, statement_timeout_ms=300)
        try:
            try:
                await db.fetch("select pg_sleep(3)")
            except psycopg.errors.QueryCanceled as e:
                assert "statement timeout" in str(e)
            else:
                raise AssertionError("the statement was not cancelled")
            # the connection is still good afterwards
            assert (await db.fetch("select 1 as n"))[0]["n"] == 1
        finally:
            await db.close()

    run(go())


def test_lets_a_statement_under_the_limit_finish(database_url):
    client = db_client()

    async def go():
        db = client.create_db(database_url, statement_timeout_ms=2000)
        try:
            assert await db.fetch("select pg_sleep(0.05)")
        finally:
            await db.close()

    run(go())


def test_has_no_limit_when_none_is_given_or_when_it_is_0(database_url):
    client = db_client()

    async def go():
        for options in ({}, {"statement_timeout_ms": 0}):
            db = client.create_db(database_url, **options)
            try:
                rows = await db.fetch("show statement_timeout")
                assert rows[0]["statement_timeout"] == "0"
            finally:
                await db.close()

    run(go())
