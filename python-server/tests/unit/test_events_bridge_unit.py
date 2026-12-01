"""White-box part of node-reference:server/test/events-bridge.test.ts (1 of 5 cases; the other 4 are black-box in
tests/blackbox/test_events_bridge.py). Module not built yet.

Contract chosen: qbase_server.events.create_event_bus() -> bus with on_publish(fn) -> off() and emit_publish(diagram_id, version).
"""

from __future__ import annotations

from helpers import impl


def test_stays_inside_one_process_without_a_bridge():
    bus = impl("qbase_server.events").create_event_bus()
    seen: list[tuple] = []
    off = bus.on_publish(lambda *a: seen.append(a))
    bus.emit_publish("d", 1)
    off()
    bus.emit_publish("d", 2)
    assert seen == [("d", 1)]
