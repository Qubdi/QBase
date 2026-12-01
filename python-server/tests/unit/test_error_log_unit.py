"""Port of node-reference:server/test/error-log.test.ts (4 cases). White-box: qbase_server.lib.safe_error, qbase_server.main
(create_app), qbase_server.config, qbase_server.db.client (module not built yet).

Contract chosen: `qbase_server.lib.safe_error.safe_error(err) -> dict` with keys name, message, code (optional), cause
(optional dict with name/code/constraint/table) and stack (the traceback frames only, from a raised exception).
`qbase_server.db.client.QueryError(query, params, cause)` is the Python counterpart of Drizzle's DrizzleQueryError: an
Exception whose message carries the statement and the values, with the driver error as `__cause__`/`cause`; the
driver error here is a plain Exception with `code`, `detail` and `constraint` attributes (what psycopg's diag gives).
A non-Exception value gives name 'NonError'. For the handler case: `create_app(config, db, log_stream=None)` is an ASGI
app logging JSON lines to `log_stream` (a text stream) at config["log_level"]; `db` is any object whose query methods
(fetch, fetchrow, execute) raise QueryError and that forwards the rest to a real db. Log line for a failed request
contains 'request failed' and the safe_error output.
"""

from __future__ import annotations

import asyncio
import io

import httpx

from helpers import impl

QAUTH_ENV = {"QAUTH_URL": "https://qauth.example.com", "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32}
SECRET = "SECRET-PARAM-9f3a7c"


def safe_error_mod():
    return impl("qbase_server.lib.safe_error")


def query_error():
    driver = Exception(f'invalid input syntax for type uuid: "{SECRET}"')
    driver.code = "22P02"
    driver.detail = f"Key (email)=({SECRET}) already exists."
    driver.constraint = "users_email_key"
    err = impl("qbase_server.db.client").QueryError('select "id" from "users" where "email" = $1', [SECRET], driver)
    err.__cause__ = driver
    return err


def raised(exc):
    """An exception as the server sees it: raised, so it has a traceback."""
    try:
        raise exc
    except Exception as e:  # noqa: BLE001
        return e


class TestSafeError:
    def test_keeps_the_kind_of_failure_and_none_of_the_values(self):
        import json

        out = safe_error_mod().safe_error(raised(query_error()))
        text = json.dumps(out)
        assert SECRET not in text
        assert 'select "id"' not in text
        # Node's Error.name 'Error' has no Python counterpart for QueryError: any non-empty name is kept as is
        assert out["name"]
        assert out["cause"]["code"] == "22P02"
        assert out["cause"]["constraint"] == "users_email_key"
        assert "22P02" in out["message"]

    def test_keeps_an_ordinary_error_as_it_is_with_its_frames(self):
        out = safe_error_mod().safe_error(raised(TypeError("x is not a function")))
        assert out["name"] == "TypeError"
        assert out["message"] == "x is not a function"
        # Node's 'at ' frames are Python's 'File "...", line N' frames
        assert 'File "' in out["stack"]
        assert "x is not a function" not in out["stack"]

    def test_says_something_for_a_value_that_is_not_an_error(self):
        assert safe_error_mod().safe_error("boom")["name"] == "NonError"


class FailingDb:
    """a database that fails the way the db client reports a failed query"""

    QUERY_METHODS = ("fetch", "fetchrow", "fetchval", "execute", "select")

    def __init__(self, db) -> None:
        self._db = db

    def __getattr__(self, name):
        if name in self.QUERY_METHODS:
            async def fail(*args, **kwargs):
                raise query_error()

            return fail
        return getattr(self._db, name)


class TestTheErrorHandler:
    def test_does_not_write_the_query_values_of_a_failed_request_to_the_log(self, database_url):
        db_client = impl("qbase_server.db.client")
        main = impl("qbase_server.main")
        cfg = impl("qbase_server.config")
        stream = io.StringIO()

        async def go():
            db = db_client.create_db(database_url)
            try:
                config = {**cfg.load_config({"DATABASE_URL": database_url, "LOG_LEVEL": "error", **QAUTH_ENV}), "database_url": database_url}
                app = main.create_app(config, FailingDb(db), log_stream=stream)
                transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    return await client.get("/projects", headers={"cookie": "qbase_session=anything"})
            finally:
                await db.close()

        res = asyncio.run(go())
        assert res.status_code == 500
        assert res.json() == {"error": "internal_error"}
        log = stream.getvalue()
        assert "request failed" in log
        assert "22P02" in log
        assert SECRET not in log
        # JSON-escaped and plain forms of the statement
        assert 'select \\"id\\"' not in log
        assert 'select "id"' not in log
