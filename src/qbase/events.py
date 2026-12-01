"""Port of node-reference:server/src/events.ts: in-process pub/sub that pushes "new version", "link changed" and lock messages to open
streams. Alone it reaches the listeners of this process; with a bridge it reaches those of every replica sharing the
database, through Postgres LISTEN/NOTIFY. Events that fall in a gap while the listening connection is down are not
replayed."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

import psycopg

_background: set[asyncio.Future[Any]] = set()


def spawn(coro: Any) -> None:
    """Runs a coroutine on its own, keeping a reference so it is not collected half done."""
    task = asyncio.ensure_future(coro)
    _background.add(task)
    task.add_done_callback(_background.discard)


# the Postgres channel the replicas tell each other about publishes on
EVENTS_CHANNEL = "qubdi_events"

LockEvent = dict[str, Any]


def listen_client_config(database_url: str) -> dict[str, Any]:
    """How the listening connection is opened. It sits idle between events, so a link dropped without a close (a NAT or a
    firewall forgetting it) is never noticed unless the OS probes it: keepalive does, and the connection then fails and
    listens again."""
    return {"conninfo": database_url, "keepalives": 1, "keepalives_idle": 10}


def _is_lock_event(e: Any) -> bool:
    """A NOTIFY from outside is untrusted input: only a well-formed lock event gets through."""
    if not isinstance(e, dict):
        return False
    if not all(isinstance(e.get(k), str) for k in ("diagramId", "toUser", "toEditor", "pokeId")):
        return False
    if e.get("kind") == "poke":
        return isinstance(e.get("from"), str) and isinstance(e.get("expiresAt"), str)
    return e.get("kind") == "poke-result" and e.get("outcome") in ("accepted", "declined", "left")


class PgListener:
    """The real listening connection: one psycopg connection that LISTENs and hands notifications to handlers."""

    def __init__(self, conn: psycopg.AsyncConnection[Any]) -> None:
        self.conn = conn
        self.handlers: list[Callable[[str, str], None]] = []
        self.on_lost: Callable[[], None] | None = None
        self.task: asyncio.Task[None] | None = None

    def add_notification_handler(self, fn: Callable[[str, str], None]) -> None:
        self.handlers.append(fn)

    def set_lost_handler(self, fn: Callable[[], None]) -> None:
        self.on_lost = fn

    async def listen(self, channel: str) -> None:
        await self.conn.execute(f"LISTEN {channel}")
        self.task = asyncio.ensure_future(self._read())

    async def _read(self) -> None:
        try:
            async for note in self.conn.notifies():
                for fn in self.handlers:
                    fn(note.channel, note.payload)
        except Exception:
            pass
        if self.on_lost is not None:
            self.on_lost()

    async def close(self) -> None:
        if self.task is not None:
            self.task.cancel()
        with contextlib.suppress(Exception):
            await self.conn.close()


async def connect_listener(database_url: str) -> PgListener:
    conn = await psycopg.AsyncConnection.connect(**listen_client_config(database_url), autocommit=True)
    return PgListener(conn)


class EventBus:
    def __init__(self) -> None:
        self._listeners: dict[str, list[Callable[..., None]]] = {"publish": [], "link": [], "lock": []}
        # tells this bus's own notifications from the other replicas'
        self._origin = str(uuid.uuid4())
        self._send: Callable[[str], Awaitable[Any]] | None = None

    def _emit(self, kind: str, *args: Any) -> None:
        for fn in list(self._listeners[kind]):
            fn(*args)

    def _on(self, kind: str, fn: Callable[..., None]) -> Callable[[], None]:
        self._listeners[kind].append(fn)

        def off() -> None:
            if fn in self._listeners[kind]:
                self._listeners[kind].remove(fn)

        return off

    def _relay(self, msg: dict[str, Any]) -> None:
        send = self._send
        if send is None:
            return

        async def go() -> None:
            try:
                await send(json.dumps({"o": self._origin, **msg}, separators=(",", ":")))
            except Exception as err:
                logging.error(f"Event relay failed: {err}")

        spawn(go())

    def _receive(self, payload: str) -> None:
        try:
            msg = json.loads(payload)
        except ValueError:
            return
        # valid JSON is not always an object: a NOTIFY of `null` or `7` parses fine
        if not isinstance(msg, dict) or msg.get("o") == self._origin:
            return
        kind = msg.get("t")
        if kind == "publish" and isinstance(msg.get("d"), str):
            self._emit("publish", msg["d"], msg.get("v"))
        elif kind == "link" and isinstance(msg.get("l"), str):
            self._emit("link", msg["l"])
        elif kind == "lock" and _is_lock_event(msg.get("e")):
            self._emit("lock", msg["e"])

    def emit_publish(self, diagram_id: str, version: int) -> None:
        self._emit("publish", diagram_id, version)
        self._relay({"t": "publish", "d": diagram_id, "v": version})

    def emit_link_changed(self, link_id: str) -> None:
        self._emit("link", link_id)
        self._relay({"t": "link", "l": link_id})

    def emit_lock_event(self, event: LockEvent) -> None:
        self._emit("lock", event)
        self._relay({"t": "lock", "e": event})

    def on_publish(self, fn: Callable[[str, int], None]) -> Callable[[], None]:
        return self._on("publish", fn)

    def on_lock_event(self, fn: Callable[[LockEvent], None]) -> Callable[[], None]:
        return self._on("lock", fn)

    def on_link_changed(self, fn: Callable[[str], None]) -> Callable[[], None]:
        return self._on("link", fn)

    async def start_bridge(
        self,
        *,
        database_url: str,
        notify: Callable[[str, str], Awaitable[Any]],
        retry_ms: int = 2_000,
        connect: Callable[[str], Awaitable[Any]] = connect_listener,
    ) -> Callable[[], Awaitable[None]]:
        """Starts relaying; resolves once listening (or after the first failed try) and returns the stop function."""
        stopped = False
        client: Any = None
        retry: asyncio.TimerHandle | None = None

        def schedule() -> None:
            nonlocal retry
            if stopped or retry is not None:
                return

            def again() -> None:
                nonlocal retry
                retry = None
                spawn(listen())

            retry = asyncio.get_event_loop().call_later(retry_ms / 1000, again)

        async def listen() -> None:
            nonlocal client
            if stopped:
                return
            listener = None
            try:
                listener = await connect(database_url)

                def lost() -> None:
                    nonlocal client
                    if client is listener:
                        client = None
                    if listener is not None:
                        spawn(_quiet_close(listener))
                    schedule()

                setter = getattr(listener, "set_lost_handler", None)
                if setter is not None:
                    setter(lost)
                listener.add_notification_handler(
                    lambda channel, payload: self._receive(payload) if channel == EVENTS_CHANNEL and payload else None
                )
                await listener.listen(EVENTS_CHANNEL)
                if stopped:
                    await listener.close()
                    return
                client = listener
            except Exception as err:
                logging.error(f"Event listener failed to start: {err}")
                if listener is not None:
                    await _quiet_close(listener)
                schedule()

        self._send = lambda payload: notify(EVENTS_CHANNEL, payload)
        await listen()

        async def stop() -> None:
            nonlocal stopped, client
            stopped = True
            self._send = None
            if retry is not None:
                retry.cancel()
            current, client = client, None
            if current is not None:
                await _quiet_close(current)

        return stop


async def _quiet_close(listener: Any) -> None:
    with contextlib.suppress(Exception):
        await listener.close()


def create_event_bus() -> EventBus:
    return EventBus()


# the bus the server uses; the app starts its bridge
default_bus = create_event_bus()
emit_publish = default_bus.emit_publish
emit_link_changed = default_bus.emit_link_changed
emit_lock_event = default_bus.emit_lock_event
on_publish = default_bus.on_publish
on_link_changed = default_bus.on_link_changed
on_lock_event = default_bus.on_lock_event
start_event_bridge = default_bus.start_bridge
