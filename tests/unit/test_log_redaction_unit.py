"""Port of node-reference:server/test/log-redaction.test.ts (3 cases). White-box: qbase.main (redact_share_token, create_app),
qbase.config, qbase.db.client (module not built yet).

Contract chosen: `qbase.main.redact_share_token(url) -> str` replaces the token after a leading `/s/` (or
`/api/s/`) with `[redacted]`; `create_app(config, db, log_stream=None)` is an ASGI app (driven by httpx.ASGITransport)
that writes one access-log line per request to `log_stream` at config["log_level"], carrying the redacted url.
Deviation: the Node test builds its own Fastify with a `/s/:token` route; the Python test uses create_app and its
real share route (answering 404 for an unknown token), since the status is not the point, the log line is.
"""

from __future__ import annotations

import asyncio
import io

import httpx

from helpers import impl

QAUTH_ENV = {"QAUTH_URL": "https://qauth.example.com", "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32}

UNTOUCHED = ["/health", "/diagrams/1/share-links", "/auth/me", "/s", "/s/", "/stats/s/abc"]


def redact(url: str) -> str:
    return impl("qbase.main").redact_share_token(url)


class TestRequestLog:
    def test_hides_a_share_token_wherever_the_share_path_appears(self):
        assert redact("/s/abc123") == "/s/[redacted]"
        assert redact("/s/abc123/events") == "/s/[redacted]/events"
        assert redact("/s/abc123?x=1") == "/s/[redacted]?x=[redacted]"
        assert redact("/api/s/abc123") == "/api/s/[redacted]"
        assert redact("/api/s/abc123/events?x=1") == "/api/s/[redacted]/events?x=[redacted]"

    def test_keeps_only_the_names_of_query_values(self):
        assert redact("/api/admin/users?q=a%40b.c&limit=5") == "/api/admin/users?q=[redacted]&limit=[redacted]"

    def test_leaves_every_other_path_alone(self):
        for url in UNTOUCHED:
            assert redact(url) == url, url

    def test_keeps_the_token_out_of_a_fastify_log_line(self, database_url):
        # "Fastify" in the title: here the app's own request log (see the docstring)
        db_client = impl("qbase.db.client")
        main = impl("qbase.main")
        cfg = impl("qbase.config")
        stream = io.StringIO()

        async def go():
            db = db_client.create_db(database_url)
            try:
                config = {**cfg.load_config({"DATABASE_URL": database_url, "LOG_LEVEL": "info", **QAUTH_ENV}), "database_url": database_url}
                app = main.create_app(config, db, log_stream=stream)
                transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
                async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                    await client.get("/s/SECRET-TOKEN-VALUE")
            finally:
                await db.close()

        asyncio.run(go())
        log = stream.getvalue()
        assert "/s/[redacted]" in log
        assert "SECRET-TOKEN-VALUE" not in log
