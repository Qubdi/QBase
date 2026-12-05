"""The database client's own behaviour (src/qbase/db/client.py): how it hands SQL to the driver, and how the pool treats
connections that the other side has cut. The black-box suite covers the queries themselves; these are the two things only
the client can get wrong without any route noticing at once."""

from __future__ import annotations

import asyncio
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest

from conftest import pg_url
from faults import FaultProxy
from qbase.db import client


class TestHowSqlIsHandedToTheDriver:
    def test_named_binds_become_the_drivers_placeholders(self):
        assert client.to_psycopg("select * from t where a = :a and b = :b_2") == b"select * from t where a = %(a)s and b = %(b_2)s"

    def test_a_cast_is_not_a_bind(self):
        # as with SQLAlchemy's text(), `:x::text` is not a bind (this code base writes CAST(:x AS text)); `now()::date` is a cast
        assert client.to_psycopg("select CAST(:x AS text), now()::date") == b"select CAST(%(x)s AS text), now()::date"

    def test_a_literal_percent_sign_is_doubled(self):
        assert client.to_psycopg("select 1 where a like 'ab%' and b = :b") == b"select 1 where a like 'ab%%' and b = %(b)s"

    def test_an_escaped_colon_stays_a_colon(self):
        assert client.to_psycopg(r"select '12\:30', :t") == b"select '12:30', %(t)s"

    def test_the_same_statement_is_converted_once(self):
        first = client.to_psycopg("select :once")
        assert client.to_psycopg("select :once") is first

    def test_a_non_postgres_url_is_refused(self):
        with pytest.raises(ValueError, match="PostgreSQL"):
            client.create_db("mysql://x@y/z")


def test_runs_percent_signs_and_colons_through_a_real_database(database_url):
    async def go():
        db = client.create_db(database_url)
        try:
            row = await db.fetchrow("select 'ab%' like 'ab%' as p, CAST(:t AS text) as t, '12\\:30' as c", {"t": "x"})
            assert row == {"p": True, "t": "x", "c": "12:30"}
        finally:
            await db.close()

    asyncio.run(go())


def test_a_connection_cut_while_idle_is_replaced_without_a_failed_request(database_url):
    """The server, a proxy or a firewall may close an idle connection. The next request must not pay for it: the pool finds the
    connection dead when it is handed out and opens another (this used to fail once per cut connection)."""

    async def go():
        parts = urlsplit(pg_url("qbase_spec"))
        proxy = FaultProxy("127.0.0.1", urlsplit(database_url).port or 5432)
        url = urlunsplit(parts._replace(netloc=f"{parts.netloc.rsplit('@', 1)[0]}@127.0.0.1:{proxy.port}"))
        db = client.create_db(url)
        try:
            assert await db.fetchval("select 1") == 1
            for _ in range(3):
                proxy.set_mode("refuse")  # drops every open connection
                proxy.set_mode("ok")
                assert await asyncio.wait_for(db.fetchval("select 1"), 3) == 1
        finally:
            await db.close()
            proxy.close()

    asyncio.run(go())


def test_a_database_that_is_down_fails_a_request_and_the_next_one_works_when_it_is_back(database_url):
    async def go():
        parts = urlsplit(pg_url("qbase_spec"))
        proxy = FaultProxy("127.0.0.1", urlsplit(database_url).port or 5432)
        url = urlunsplit(parts._replace(netloc=f"{parts.netloc.rsplit('@', 1)[0]}@127.0.0.1:{proxy.port}"))
        db = client.create_db(url)
        try:
            assert await db.fetchval("select 1") == 1
            proxy.set_mode("refuse")
            with pytest.raises(TimeoutError):  # a refused proxy never answers: the caller's own deadline ends the wait
                await asyncio.wait_for(db.fetchval("select 1"), 1)
            proxy.set_mode("ok")
            assert await asyncio.wait_for(db.fetchval("select 1"), 3) == 1
        finally:
            await db.close()
            proxy.close()

    asyncio.run(go())


def test_a_transaction_left_open_is_ended_by_the_database_after_a_minute_by_default(database_url):
    async def go():
        db = client.create_db(database_url)
        off = client.create_db(database_url, idle_in_transaction_timeout_ms=0)
        try:
            assert await db.fetchval("show idle_in_transaction_session_timeout") == "1min"
            assert await off.fetchval("show idle_in_transaction_session_timeout") == "0"
        finally:
            await db.close()
            await off.close()

    asyncio.run(go())


def test_a_connection_idle_inside_a_transaction_is_ended_and_the_pool_carries_on(database_url):
    async def go():
        db = client.create_db(database_url, idle_in_transaction_timeout_ms=300)
        watcher = client.create_db(database_url, idle_in_transaction_timeout_ms=0)
        try:
            with pytest.raises(client.QueryError) as caught:
                async with db.transaction() as tx:
                    pid = await tx.fetchval("select pg_backend_pid()")
                    # idle inside the transaction until the database has ended the session (polled, not slept)
                    for _ in range(200):
                        if not await watcher.fetchval("select count(*) from pg_stat_activity where pid = :p", {"p": pid}):
                            break
                        await asyncio.sleep(0.05)
                    await tx.fetchval("select 1")
            # the database's own reason is the cause
            assert isinstance(caught.value.cause, psycopg.errors.IdleInTransactionSessionTimeout)
            # the dead connection is not handed out again
            assert await asyncio.wait_for(db.fetchval("select 1"), 3) == 1
        finally:
            await db.close()
            await watcher.close()

    asyncio.run(go())
