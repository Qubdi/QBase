"""Runs the server process (port of the listen and signal part of server/src/server.ts).

uvicorn serves; this module owns the signals and the way the process ends: SIGTERM and SIGINT, an unhandled error in a
task and an exception that leaves the main coroutine all go through `shutdown.create_shutdown`, so the close order and
the forced exit are the same for each. An unhandled error also exits 1."""

from __future__ import annotations

import asyncio
import contextlib
import os
import signal
import sys
from collections.abc import Awaitable, Callable, Iterator
from typing import Any

import uvicorn

from qbase_server.config import Config
from qbase_server.events import start_event_bridge
from qbase_server.lib.safe_error import safe_error
from qbase_server.maintenance import start_maintenance
from qbase_server.shutdown import create_shutdown
from qbase_server.startup import run_startup_tasks

_SIGNAL_NAME = {"unhandled rejection": "unhandledRejection", "uncaught exception": "uncaughtException"}


def crash_handler(
    log_error: Callable[..., Any], shutdown: Callable[..., Awaitable[None]]
) -> Callable[[str, BaseException], Awaitable[None]]:
    """`on_error(kind, exc)`: logs the error with its kind ('unhandled rejection' or 'uncaught exception'), then starts
    the shutdown as crashed, so the exit code is 1."""

    async def on_error(kind: str, exc: BaseException) -> None:
        log_error(kind, exc)
        await shutdown(_SIGNAL_NAME.get(kind, "uncaughtException"), True)

    return on_error


class Server(uvicorn.Server):
    stop_bridge: Any = None
    stop_maintenance: Any = None

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield  # the signals belong to `run_server`, which closes in its own order

    async def shutdown(self, sockets: list | None = None) -> None:  # type: ignore[type-arg]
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


def _exit_process(code: int) -> None:
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


async def run_server(app: Any, config: Config, keep_alive_s: int = 5) -> int:
    log = app.log
    server = Server(
        uvicorn.Config(
            app,
            host=config.host,
            port=config.port,
            log_config=None,
            access_log=False,
            server_header=False,
            proxy_headers=False,
            timeout_keep_alive=keep_alive_s,
        )
    )
    loop = asyncio.get_running_loop()
    serving = asyncio.ensure_future(server.serve())

    async def stop_maintenance() -> None:
        if server.stop_maintenance is not None:
            await server.stop_maintenance()

    async def stop_events() -> None:
        if server.stop_bridge is not None:
            await server.stop_bridge()

    async def close_app() -> None:
        for close in list(getattr(app, "open_streams", [])):
            close()
        server.should_exit = True
        await asyncio.wait([serving])

    shutdown = create_shutdown(
        {
            "stop_maintenance": stop_maintenance,
            "close_app": close_app,
            "stop_events": stop_events,
            "close_pool": app.db.close,
            "exit": _exit_process,
            "log": lambda message: print(message, flush=True),
            "log_error": lambda message, err: print(f"{message}: {safe_error(err)}", file=sys.stderr, flush=True),
        }
    )
    on_error = crash_handler(lambda kind, exc: log.error({"err": safe_error(exc)}, kind), shutdown)
    tasks: set[asyncio.Task[None]] = set()

    def spawn(coro: Awaitable[None]) -> None:
        task = asyncio.ensure_future(coro)
        tasks.add(task)
        task.add_done_callback(tasks.discard)

    def on_signal(name: str) -> None:
        spawn(shutdown(name))

    def on_loop_error(_loop: asyncio.AbstractEventLoop, ctx: dict[str, Any]) -> None:
        spawn(on_error("unhandled rejection", ctx.get("exception") or RuntimeError(ctx["message"])))

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, on_signal, sig.name)
    loop.set_exception_handler(on_loop_error)
    try:
        await asyncio.shield(serving)
    except Exception as exc:
        await on_error("uncaught exception", exc)
    while tasks:  # a shutdown in progress ends the process itself
        await asyncio.wait(list(tasks))
    return 0
