"""Port of node-reference:server/src/startup.ts: what runs once after the migrations and before the server listens.

A failure of either re-seal leaves the values as they were and never stops the server from starting."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

from qbase_server.config import Config
from qbase_server.db.client import Db
from qbase_server.drift.reseal import reseal_plaintext_webhooks
from qbase_server.lib.safe_error import safe_error
from qbase_server.reseal import reseal_stored_secrets


class StartupLog:
    """Where the start-up tasks write to: the console, or a fake in a test."""

    def __init__(
        self,
        log: Callable[[str], None] | None = None,
        warn: Callable[[str], None] | None = None,
        error: Callable[..., None] | None = None,
    ) -> None:
        self.log = log or (lambda message: print(message, flush=True))
        self.warn = warn or (lambda message: print(message, file=sys.stderr, flush=True))
        self.error = error or (
            lambda message, detail=None: print(
                message, detail if detail is not None else "", file=sys.stderr, flush=True
            )
        )


async def run_startup_tasks(db: Db, config: Config, out: StartupLog | None = None) -> Config:
    out = out or StartupLog()
    # webhook URLs saved before encryption existed are sealed now. A failure here leaves them readable as before; it must not
    # stop the server from starting.
    if config.secrets_key:
        try:
            sealed = await reseal_plaintext_webhooks(db, config.secrets_key)
            if sealed > 0:
                out.log(f"Encrypted {sealed} saved webhook URL(s)")
        except Exception as err:
            out.error("Could not encrypt saved webhook URLs:", safe_error(err)["message"])

    # values sealed in the old format, or with the shared key from before purposes existed, are written again in the current
    # one, so no open path falls back to the shared key. A failure leaves them as they were and does not stop the server.
    try:
        for c in await reseal_stored_secrets(db, config.secrets_key or None, config.connection_key):
            if c["resealed"] > 0:
                out.log(f"Re-sealed {c['resealed']} value(s) in {c['column']}")
            if c["unreadable"] > 0:
                out.warn(
                    f"Warning: {c['unreadable']} value(s) in {c['column']} could not be opened with the current key and were left as they are"
                )
    except Exception as err:
        out.error("Could not re-seal stored secrets:", safe_error(err)["message"])

    # On an empty server the first person to sign in through QAuth becomes the administrator
    if await db.fetchrow("select id from users limit 1") is None:
        out.log("No account exists yet: the first person to sign in through QAuth becomes the administrator.")
    return config


__all__: list[Any] = ["StartupLog", "run_startup_tasks"]
