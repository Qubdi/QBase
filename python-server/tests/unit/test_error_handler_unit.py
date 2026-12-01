"""Port of node-reference:server/test/error-handler.test.ts (2 cases). White-box: qbase_server.main (create_app), qbase_server.config,
qbase_server.db.client (module not built yet).

Contract chosen: `qbase_server.config.load_config(env: dict) -> dict` (snake_case keys, e.g. database_url, log_level);
`qbase_server.db.client.create_db(url)` returns a db with `await close()`; `qbase_server.main.create_app(config, db,
log_stream=None)` returns an ASGI app (a FastAPI/Starlette app) that has `add_api_route(path, endpoint, methods=[...])`
for adding a route before the first request, and that is driven here by httpx.ASGITransport. The error handler honours
a `status_code` attribute on any exception raised by a route (the Node test used `Object.assign(err, {statusCode})`):
below 500 it answers {"error": <message>}, from 500 up it answers {"error": "internal_error"} and never the message.
"""

from __future__ import annotations

import asyncio

import httpx

from helpers import impl

QAUTH_ENV = {"QAUTH_URL": "https://qauth.example.com", "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32}


class Failure(Exception):
    def __init__(self, message: str, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


def run_app(database_url, scenario):
    """Build the app on a real db, add the failing routes, run `scenario(client)` and clean up."""
    db_client = impl("qbase_server.db.client")
    main = impl("qbase_server.main")
    cfg = impl("qbase_server.config")

    async def go():
        db = db_client.create_db(database_url)
        try:
            config = {**cfg.load_config({"DATABASE_URL": database_url, "LOG_LEVEL": "silent", **QAUTH_ENV}), "database_url": database_url}
            app = main.create_app(config, db)
            for status in (400, 404, 500, 502, 503):
                # one route per status, each raising an error that carries a secret in its message
                def make(status=status):
                    async def fail():
                        raise Failure(f"detail for {status}: host=db.internal password=hunter2", status)

                    return fail

                app.add_api_route(f"/fail-{status}", make(), methods=["GET"])
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                await scenario(client)
        finally:
            await db.close()

    asyncio.run(go())


class TestErrorHandler:
    def test_keeps_the_message_for_client_errors(self, database_url):
        async def scenario(client):
            for status in (400, 404):
                res = await client.get(f"/fail-{status}")
                assert res.status_code == status
                assert f"detail for {status}" in res.json()["error"]

        run_app(database_url, scenario)

    def test_hides_the_message_for_every_server_error_not_only_500(self, database_url):
        async def scenario(client):
            for status in (500, 502, 503):
                res = await client.get(f"/fail-{status}")
                assert res.status_code == status
                assert res.json() == {"error": "internal_error"}
                assert "hunter2" not in res.text

        run_app(database_url, scenario)
