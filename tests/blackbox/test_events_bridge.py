"""Black-box part of node-reference:server/test/events-bridge.test.ts (4 of 5 cases; "stays inside one process without a bridge" is
white-box in tests/unit/test_events_bridge_unit.py).

Node: two event buses stood for two replicas sharing one database. Here: two server processes on one database
(start_target.extra()); a "listener" is a live share viewer (GET /s/{token}/events) on each; what the bus delivered is
what the viewer receives ("event: version" for a publish; the stream ending for a link change).
  - "once to its own": the viewer of the publishing process gets exactly one version event.
  - "ignores a payload that is not one of its messages": junk is sent with pg_notify on channel qubdi_events (literal from
    events.ts); the viewer must get nothing and the server must keep answering.
  - "listens again after its connection was cut": the LISTEN connections are terminated from SQL (query = 'LISTEN
    qubdi_events'); publishes are then repeated until the other process's viewer hears one (Node's bridge retried after
    50 ms; the real retry is longer, so the wait is up to 20 s).
"""

from __future__ import annotations

import time

import psycopg
import pytest
from sse_viewer import SseViewer

from helpers import SAMPLE_CONTENT, Session

CHANNEL = "qubdi_events"


@pytest.fixture
def world(session: Session, start_target, database_url):
    admin = session.register_user("admin@example.com")
    diagram = session.create_diagram(admin, "Shared")
    made = session.client.post(f"/diagrams/{diagram}/share-links", headers=admin.headers, json={"live": True})
    assert made.status_code == 201
    viewers: list[SseViewer] = []
    with start_target.extra() as second, psycopg.connect(database_url, autocommit=True) as conn:

        def watch(base_url: str) -> SseViewer:
            v = SseViewer(base_url, made.json()["token"])
            viewers.append(v)
            return v

        try:
            yield {
                "s": session,
                "admin": admin,
                "diagram": diagram,
                "link_id": made.json()["id"],
                "second": second,
                "watch": watch,
                "conn": conn,
            }
        finally:
            for v in viewers:
                v.close()


def publish(w, name: str = "v1"):
    s, admin, d = w["s"], w["admin"], w["diagram"]
    saved = s.client.put(
        f"/diagrams/{d}",
        headers=admin.headers,
        json=s.with_base(admin, d, {"content": {**SAMPLE_CONTENT, "name": name}}),
    )
    assert saved.status_code == 200, saved.text
    res = s.client.post(f"/diagrams/{d}/publish", headers=admin.headers, json={})
    assert res.status_code in (200, 201), res.text


def probe(w, viewer, versions_after: int) -> None:
    """A message from a third replica, sent after everything the test sent before it. The database delivers in order, so
    when the viewer has this one, the process has handled every earlier message: what it did not deliver by now, it
    never will (a positive marker, instead of a sleep that a slow run outgrows)."""
    payload = '{"o":"probe","t":"publish","d":"%s","v":9999}' % w["diagram"]
    w["conn"].execute("select pg_notify(%s, %s)", (CHANNEL, payload))
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline and viewer.versions() < versions_after:
        time.sleep(0.05)
    assert viewer.versions() == versions_after


class TestEventsBetweenReplicas:
    def test_delivers_a_publish_to_the_other_replica_and_once_to_its_own(self, world):
        on_a = world["watch"](world["s"].base_url)
        on_b = world["watch"](world["second"].base_url)
        publish(world)
        assert on_b.wait_for("event: version")
        # a stray echo of the publish would reach the first process before this probe does
        probe(world, on_a, 2)
        assert on_b.versions() >= 1

    def test_delivers_a_link_change_to_the_other_replica(self, world):
        on_b = world["watch"](world["second"].base_url)
        res = world["s"].client.delete(
            f"/diagrams/{world['diagram']}/share-links/{world['link_id']}", headers=world["admin"].headers
        )
        assert res.status_code == 204
        assert on_b.wait_ended(5)

    def test_ignores_a_payload_that_is_not_one_of_its_messages(self, world):
        on_a = world["watch"](world["s"].base_url)
        conn = world["conn"]
        conn.execute("select pg_notify(%s, %s)", (CHANNEL, "not json"))
        conn.execute("select pg_notify(%s, %s)", (CHANNEL, '{"o":"x","t":"nope"}'))
        probe(world, on_a, 1)  # only the probe, none of the junk before it, became an event
        assert not on_a.ended
        assert world["s"].client.get("/health").status_code == 200

    def test_listens_again_after_its_connection_was_cut(self, world):
        on_b = world["watch"](world["second"].base_url)
        world["conn"].execute(
            "select pg_terminate_backend(pid) from pg_stat_activity "
            "where query = 'LISTEN qubdi_events' and pid <> pg_backend_pid()"
        )
        deadline = time.monotonic() + 20
        i = 0
        while time.monotonic() < deadline and not on_b.wait_for("event: version", 1.0):
            i += 1
            publish(world, f"after {i}")
        assert on_b.versions() >= 1
