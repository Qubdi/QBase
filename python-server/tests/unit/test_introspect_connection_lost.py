"""Port of node-reference:server/test/introspect-connection-lost.test.ts (5 cases). White-box: qbase_server.introspect.connection_watch,
.postgres and .sqlserver (not built yet).

Contract chosen:
  - a driver connection is any object with `on_error(callback)`, which registers a callback that receives the exception the
    driver raises when the target drops the connection (Node: the 'error' event of the emitter; the test's own Emitter below
    raises when nobody listens, as Node's EventEmitter does, because that is what ends a process).
  - `watch_connection(source, password)` registers the callback and returns a watch with `is_lost()` and `assert_alive()`
    (raises ConnectionLostError once lost). A drop is logged with `logging.error`: "Introspection connection lost: <reason>"
    with the password replaced by "***".
  - `PostgresIntrospector(client, watch)` and `SqlServerIntrospector(pool, watch)`: `await catalog()` raises
    ConnectionLostError without sending anything down a lost connection (Postgres: only BEGIN/ROLLBACK/COMMIT/SET/START may
    have been sent; SQL Server: no request at all). `client.query` is a coroutine function, `pool.request` a plain function.
"""

from __future__ import annotations

import asyncio
import logging
import re

import pytest

from helpers import impl


def watch_mod():
    return impl("qbase_server.introspect.connection_watch")


class Emitter:
    def __init__(self):
        self.listeners = []

    def on_error(self, fn):
        self.listeners.append(fn)

    def emit_error(self, error: Exception):
        if not self.listeners:
            raise error  # an 'error' with no listener throws: this is what would end the process
        for fn in self.listeners:
            fn(error)


def dropped(source: Emitter, message: str = "Connection terminated unexpectedly") -> None:
    source.emit_error(Exception(message))


class TestADroppedIntrospectionConnection:
    def test_does_not_throw_out_of_the_emitter_once_watched_and_marks_the_connection_dead(self):
        mod = watch_mod()
        source = Emitter()
        watch = mod.watch_connection(source, "hunter2")
        assert watch.is_lost() is False
        watch.assert_alive()
        dropped(source)
        assert watch.is_lost() is True
        with pytest.raises(mod.ConnectionLostError):
            watch.assert_alive()

    def test_would_crash_without_the_listener_the_failure_this_guards_against(self):
        watch_mod()  # the module must exist for this case to count (the emitter is the test's own)
        with pytest.raises(Exception, match="Connection terminated unexpectedly"):
            dropped(Emitter())

    def test_logs_the_reason_with_the_password_scrubbed_out(self, caplog):
        mod = watch_mod()
        source = Emitter()
        with caplog.at_level(logging.ERROR):
            mod.watch_connection(source, "hunter2")
            dropped(source, "password authentication failed for hunter2 at host")
        text = "\n".join(r.getMessage() for r in caplog.records)
        assert "Introspection connection lost" in text
        assert "hunter2" not in text
        assert "***" in text

    def test_makes_the_next_postgres_step_fail_plainly_instead_of_using_the_dead_client(self):
        mod, pg = watch_mod(), impl("qbase_server.introspect.postgres")
        sent: list[str] = []

        class Client(Emitter):
            async def query(self, sql, *args):
                sent.append(str(sql))
                return {"rows": []}

            async def end(self):
                return None

        client = Client()
        watch = mod.watch_connection(client, "pw")
        intro = pg.PostgresIntrospector(client, watch)
        dropped(client)
        # the catalog query itself is never sent down the dead client
        with pytest.raises(mod.ConnectionLostError):
            asyncio.run(intro.catalog())
        assert all(re.match(r"(BEGIN|ROLLBACK|COMMIT|SET|START)", q.strip(), re.I) for q in sent)

    def test_makes_the_next_sql_server_step_fail_plainly_instead_of_using_the_dead_pool(self):
        mod, ms = watch_mod(), impl("qbase_server.introspect.sqlserver")
        requests: list[object] = []

        class Pool(Emitter):
            def request(self, *a):
                requests.append(a)

            async def close(self):
                return None

        pool = Pool()
        watch = mod.watch_connection(pool, "pw")
        intro = ms.SqlServerIntrospector(pool, watch)
        dropped(pool)
        with pytest.raises(mod.ConnectionLostError):
            asyncio.run(intro.catalog())
        assert requests == []
