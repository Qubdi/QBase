"""The request body limit: BODY_LIMIT_KB for every API request, a route's own limit where it sets one
(qbase_server.lib.body_limit), checked when the route reads the body (so a 401 stays ahead of a 413)."""

from __future__ import annotations

import asyncio

import httpx
from fastapi import Depends, HTTPException, Request

from helpers import impl

QAUTH_ENV = {"QAUTH_URL": "https://qauth.example.com", "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32}
LIMIT = 1024  # BODY_LIMIT_KB=1
BIG = 4096  # the limit a route raises it to


def run_app(database_url, scenario):
    db_client = impl("qbase_server.db.client")
    main = impl("qbase_server.main")
    cfg = impl("qbase_server.config")
    body_limit = impl("qbase_server.lib.body_limit")

    async def go():
        db = db_client.create_db(database_url)
        try:
            config = cfg.load_config(
                {"DATABASE_URL": database_url, "LOG_LEVEL": "silent", "BODY_LIMIT_KB": "1", **QAUTH_ENV}
            )
            app = main.create_app(config, db)

            async def echo(request: Request):
                return {"size": len(await request.body())}

            def deny():
                raise HTTPException(status_code=401, detail="unauthorized")

            app.add_api_route("/echo", echo, methods=["POST"])
            app.add_api_route("/big", echo, methods=["POST"], dependencies=[Depends(body_limit.body_limit(BIG))])
            app.add_api_route("/locked", echo, methods=["POST"], dependencies=[Depends(deny)])
            transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                await scenario(client)
        finally:
            await db.close()

    asyncio.run(go())


class TestBodyLimit:
    def test_takes_a_body_up_to_the_limit(self, database_url):
        async def scenario(client):
            res = await client.post("/echo", content=b"a" * LIMIT)
            assert res.status_code == 200
            assert res.json() == {"size": LIMIT}

        run_app(database_url, scenario)

    def test_refuses_a_body_over_the_limit_with_413(self, database_url):
        async def scenario(client):
            res = await client.post("/echo", content=b"a" * (LIMIT + 1))
            assert res.status_code == 413
            assert res.json() == {"error": "Request body is too large"}

        run_app(database_url, scenario)

    def test_counts_a_body_that_declares_no_length(self, database_url):
        async def scenario(client):
            async def chunks():
                for _ in range(LIMIT // 100 + 2):
                    yield b"a" * 100

            res = await client.post("/echo", content=chunks())
            assert res.status_code == 413

        run_app(database_url, scenario)

    def test_lets_a_route_raise_its_limit_but_not_without_end(self, database_url):
        async def scenario(client):
            assert (await client.post("/big", content=b"a" * (LIMIT * 2))).status_code == 200
            assert (await client.post("/big", content=b"a" * (BIG + 1))).status_code == 413

        run_app(database_url, scenario)

    def test_answers_401_before_it_looks_at_a_body_over_the_limit(self, database_url):
        async def scenario(client):
            res = await client.post("/locked", content=b"a" * (LIMIT * 10))
            assert res.status_code == 401

        run_app(database_url, scenario)


class TestEnvFileSyntax:
    def test_reads_quotes_comments_and_export(self):
        env_file = impl("qbase_server.lib.env_file")
        parsed = env_file.parse_env(
            "# a comment\nA=1 # trailing\nexport B='two words'\nC=\"line1\\nline2\"\nD=\"multi\nline\"\n\nE=\n"
        )
        assert parsed == {"A": "1", "B": "two words", "C": "line1\nline2", "D": "multi\nline", "E": ""}
