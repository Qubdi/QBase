"""Black-box part of node-reference:server/test/events-receive.test.ts (1 of 3 cases; the two lock-event cases are white-box in
tests/unit/test_events_receive_unit.py).

Node fed a fake pg client by hand. Here the notifications are real: pg_notify on channel qubdi_events (literal from
events.ts), and the listener is a live share viewer on the server.
  junk ('null', '7', '"text"', 'true', '[]', '{', '{}'): the viewer gets nothing and is not ended, the server answers.
  a real message from another replica: {"o":"other","t":"publish","d":<diagram>,"v":3} -> the viewer gets "event: version"
  with version 3; {"o":"other","t":"link","l":<link>} -> the link is revoked by SQL first (the viewer stays: no event yet),
  and the notification then ends the stream.
"""

from __future__ import annotations

import json
import time

import psycopg
import pytest

from helpers import Session
from sse_viewer import SseViewer

CHANNEL = "qubdi_events"


@pytest.fixture
def world(session: Session, database_url):
    admin = session.register_user("admin@example.com")
    diagram = session.create_diagram(admin, "Shared")
    made = session.client.post(f"/diagrams/{diagram}/share-links", headers=admin.headers, json={"live": True})
    assert made.status_code == 201
    viewer = SseViewer(session.base_url, made.json()["token"])
    with psycopg.connect(database_url, autocommit=True) as conn:
        try:
            yield {"s": session, "diagram": diagram, "link_id": made.json()["id"], "viewer": viewer, "conn": conn}
        finally:
            viewer.close()


class TestANotificationThatIsNotAWireMessage:
    def test_is_ignored_only_real_messages_from_another_replica_are_delivered(self, world):
        conn, viewer = world["conn"], world["viewer"]

        def send(payload: str) -> None:
            conn.execute("select pg_notify(%s, %s)", (CHANNEL, payload))

        for junk in ["null", "7", '"text"', "true", "[]", "{", "{}"]:
            send(junk)
        time.sleep(0.5)
        assert viewer.versions() == 0
        assert not viewer.ended
        assert world["s"].client.get("/health").status_code == 200

        send(json.dumps({"o": "other", "t": "publish", "d": world["diagram"], "v": 3}))
        assert viewer.wait_for("event: version")
        assert '"version":3' in viewer.text

        conn.execute("update share_links set revoked_at = now() where id = %s", (world["link_id"],))
        time.sleep(0.5)
        assert not viewer.ended
        send(json.dumps({"o": "other", "t": "link", "l": world["link_id"]}))
        assert viewer.wait_ended(5)
