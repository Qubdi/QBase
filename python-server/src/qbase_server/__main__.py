"""`python -m qbase_server`: starts the server (port of server/src/server.ts).

Settings come from the environment (and `server/.env`, real variables winning). A setting the server cannot run on is
printed and exits 1; weaker-than-expected settings are printed as warnings and do not stop it."""

from __future__ import annotations

import os
import sys
from typing import Any

import uvicorn

from qbase_server.config import ConfigError, load_config, startup_warnings
from qbase_server.db.migrate import run_migrations_sync
from qbase_server.events import start_event_bridge
from qbase_server.lib.env_file import load_env_file
from qbase_server.main import CONNECTION_TIMEOUT_MS, create_app
from qbase_server.maintenance import start_maintenance
from qbase_server.startup import run_startup_tasks


class Server(uvicorn.Server):
    stop_bridge: Any = None
    stop_maintenance: Any = None

    async def shutdown(self, sockets: list | None = None) -> None:  # type: ignore[type-arg]
        if self.stop_maintenance is not None:
            await self.stop_maintenance()
        if self.stop_bridge is not None:
            await self.stop_bridge()
        # closing the server waits for the requests being answered: an open live stream would keep it open for ever, so the
        # streams are ended first
        for close in list(getattr(self.config.app, "open_streams", [])):
            close()
        await super().shutdown(sockets=sockets)

    async def startup(self, sockets: list | None = None) -> None:  # type: ignore[type-arg]
        app: Any = self.config.app
        # re-seals old secrets and says so when the server has no account yet
        await run_startup_tasks(app.db, app.config)
        # the replicas tell each other about publishes, link changes and lock requests through the database
        self.stop_bridge = await start_event_bridge(
            database_url=app.config.database_url,
            notify=lambda channel, payload: app.db.execute("select pg_notify(:c, :p)", {"c": channel, "p": payload}),
        )
        # old rows are cleaned out now and then every hour, by one replica at a time
        self.stop_maintenance = start_maintenance(app.db, app.config)
        await super().startup(sockets=sockets)
        if not self.should_exit:
            print(f"QBase server listening on :{self.config.port}", flush=True)


def main() -> int:
    # settings live in .env (see .env.example); real environment variables win
    load_env_file()
    try:
        config = load_config(dict(os.environ))
    except ConfigError as err:
        print(err, file=sys.stderr)
        return 1
    for warning in startup_warnings(config):
        print(f"Warning: {warning}", file=sys.stderr)
    # migrations get their own connections with no statement limit: one that rewrites a large table can take longer
    # than any request should
    run_migrations_sync(config.database_url)
    app = create_app(config)
    server = Server(
        uvicorn.Config(
            app,
            host=config.host,
            port=config.port,
            log_config=None,
            access_log=False,
            server_header=False,
            proxy_headers=False,
            timeout_keep_alive=CONNECTION_TIMEOUT_MS // 1000,
        )
    )
    server.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
