"""White-box part of node-reference:server/test/events-receive.test.ts (2 of 3 cases; the junk-and-real-messages case is black-box in
tests/blackbox/test_events_receive.py). Module not built yet.

Contract chosen: qbase.events: EVENTS_CHANNEL, create_event_bus(); `await bus.start_bridge(database_url=...,
notify=..., retry_ms=..., connect=...)` returns an async stop(). `connect(database_url)` is an async factory of a listener
with `add_notification_handler(fn)` (fn(channel, payload)), `async listen(channel)` and `async close()`; the tests pass a
fake one and deliver notifications by hand (Node mocked pg.Client the same way). bus.on_lock_event(fn) and
bus.emit_lock_event(event); a lock event goes out as {"o": origin, "t": "lock", "e": event}.
"""

from __future__ import annotations

import asyncio
import json

from helpers import impl

POKE = {
    "kind": "poke",
    "diagramId": "d1",
    "toUser": "u1",
    "toEditor": "tab-1",
    "pokeId": "p1",
    "from": "b@example.com",
    "expiresAt": "2026-01-01T00:00:00.000Z",
}
RESULT = {
    "kind": "poke-result",
    "diagramId": "d1",
    "toUser": "u2",
    "toEditor": "tab-2",
    "pokeId": "p1",
    "outcome": "left",
}


class FakeListener:
    def __init__(self) -> None:
        self.handlers: list = []

    def add_notification_handler(self, fn) -> None:
        self.handlers.append(fn)

    async def listen(self, _channel: str) -> None:
        return None

    async def close(self) -> None:
        return None

    def deliver(self, channel: str, payload: str) -> None:
        for fn in self.handlers:
            fn(channel, payload)


def start(events, loop, notify=None):
    listener = FakeListener()

    async def connect(_url):
        return listener

    async def silent(_channel, _payload):
        return None

    bus = events.create_event_bus()
    stop = loop.run_until_complete(
        bus.start_bridge(database_url="postgres://unused", notify=notify or silent, retry_ms=10_000, connect=connect)
    )
    return bus, listener, stop


class TestLockEventsBetweenReplicas:
    def test_reaches_this_process_at_once_and_every_other_replica_through_the_database(self):
        events = impl("qbase.events")
        sent: list[str] = []

        async def notify(_channel, payload):
            sent.append(payload)

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            bus, _listener, stop = start(events, loop, notify)
            here: list = []
            bus.on_lock_event(here.append)
            bus.emit_lock_event(POKE)
            loop.run_until_complete(asyncio.sleep(0))
            assert here == [POKE]
            decoded = [json.loads(p) for p in sent]
            assert len(decoded) == 1 and decoded[0]["t"] == "lock" and decoded[0]["e"] == POKE
            loop.run_until_complete(stop())
        finally:
            asyncio.set_event_loop(None)
            loop.close()

    def test_is_delivered_from_another_replica_but_only_when_it_is_well_formed(self):
        events = impl("qbase.events")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            bus, listener, stop = start(events, loop)
            heard: list = []
            bus.on_lock_event(heard.append)

            def send(e, o="other"):
                listener.deliver(events.EVENTS_CHANNEL, json.dumps({"o": o, "t": "lock", "e": e}))

            send(POKE)
            send(RESULT)
            assert heard == [POKE, RESULT]

            heard.clear()
            without = lambda d, k: {x: y for x, y in d.items() if x != k}  # noqa: E731
            # not an event, missing parts, or a kind or answer nobody sends
            for junk in [
                None,
                7,
                "poke",
                {},
                {**POKE, "kind": "other"},
                without(POKE, "from"),
                {**POKE, "expiresAt": 5},
                {**RESULT, "outcome": "maybe"},
                without(RESULT, "toEditor"),
            ]:
                send(junk)  # must not raise
            # a well formed one from yet another replica still gets through
            send(POKE, "a-third-replica")
            assert len(heard) == 1
            loop.run_until_complete(stop())
        finally:
            asyncio.set_event_loop(None)
            loop.close()
