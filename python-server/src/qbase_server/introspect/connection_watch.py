"""Port of node-reference:server/src/introspect/connection-watch.ts.

An introspection connection sits open between a request's steps, and the target database can drop it at any moment. The
driver then reports the error on the connection itself; this listens, logs the reason (the password scrubbed out) and
remembers the connection is dead, so the next step fails with a plain error instead.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Protocol

log = logging.getLogger("qbase.introspect")


class ErrorSource(Protocol):
    def on_error(self, callback: Callable[[Exception], None]) -> object: ...


class ConnectionLostError(Exception):
    def __init__(self) -> None:
        super().__init__("connection lost")


class ConnectionWatch:
    def __init__(self) -> None:
        self._lost = False

    def mark_lost(self) -> None:
        self._lost = True

    def assert_alive(self) -> None:
        """Throws when the connection has been dropped."""
        if self._lost:
            raise ConnectionLostError

    def is_lost(self) -> bool:
        return self._lost


def watch_connection(source: ErrorSource, password: str) -> ConnectionWatch:
    watch = ConnectionWatch()

    def on_error(err: Exception) -> None:
        watch.mark_lost()
        text = str(err)
        if password:
            text = text.replace(password, "***")
        log.error("Introspection connection lost: %s", text[:300])

    source.on_error(on_error)
    return watch
