"""Port of node-reference:server/test/request-timeout.test.ts (1 case). White-box: qbase_server.main (module not built yet).

Contract chosen: `qbase_server.main` exports REQUEST_TIMEOUT_MS and CONNECTION_TIMEOUT_MS (both 120_000 in Node), and
`create_app(config)` returns an ASGI app with an awaitable `close()` and `app.state.http_timeouts`, a dict with
`connection_ms`, `request_ms` and `socket_ms`: the values the HTTP server is started with (Node: initialConfig
.connectionTimeout, server.requestTimeout, server.timeout). `config` comes from qbase_server.config.load_config(env).
"""

from __future__ import annotations

import asyncio

from helpers import impl


class TestSlowRequestTimeouts:
    def test_sets_a_request_and_a_connection_timeout_on_the_http_server(self, database_url):
        main = impl("qbase_server.main")
        config_module = impl("qbase_server.config")

        async def go():
            config = config_module.load_config({
                "DATABASE_URL": database_url, "LOG_LEVEL": "silent", "QAUTH_URL": "https://qauth.example.com",
                "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32,
            })
            app = main.create_app(config)
            try:
                assert main.REQUEST_TIMEOUT_MS > 0
                assert main.CONNECTION_TIMEOUT_MS > 0
                assert app.state.http_timeouts["connection_ms"] == main.CONNECTION_TIMEOUT_MS
                assert app.state.http_timeouts["request_ms"] == main.REQUEST_TIMEOUT_MS
                assert app.state.http_timeouts["socket_ms"] == main.CONNECTION_TIMEOUT_MS
            finally:
                await app.close()

        asyncio.run(go())
