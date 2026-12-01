"""`python -m qbase_server`: starts the server (port of node-reference:server/src/server.ts).

Settings come from the environment (and the `.env` of the directory it starts in, real variables winning). A setting the server cannot run on is
printed and exits 1; weaker-than-expected settings are printed as warnings and do not stop it. Serving, signals and
shutdown are in `server.py`."""

from __future__ import annotations

import asyncio
import os
import sys

from qbase_server.config import ConfigError, load_config, startup_warnings
from qbase_server.db.migrate import run_migrations_sync
from qbase_server.lib.env_file import load_env_file
from qbase_server.main import CONNECTION_TIMEOUT_MS, create_app
from qbase_server.server import raise_file_limit, run_server


def main() -> int:
    # a container's soft limit of open files (1,024) is too low for the live streams; Node raises it by itself
    raise_file_limit()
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
    return asyncio.run(run_server(app, config, CONNECTION_TIMEOUT_MS // 1000))


if __name__ == "__main__":
    sys.exit(main())
