"""Port of node-reference:server/test/link-event-before-audit.test.ts (4 cases): a link change reaches live viewers even when its log
row fails. Black-box.

Node mocked audit() to reject and listened on the event bus. Here the audit_log table is renamed for the length of the
request (every audit insert fails) and the viewer is a real live stream (GET /s/{token}/events): it must be closed by
the server, which is what "the viewers are told" does (a revoked, changed or regenerated link ends its streams).
"""

from __future__ import annotations

import httpx
import psycopg
import pytest

from helpers import Session


@pytest.fixture(scope="module")
def world(module_session: Session, database_url: str):
    s = module_session
    admin = s.register_user("admin@example.com")
    diagram = s.create_diagram(admin, "Shared")
    assert s.client.post(f"/diagrams/{diagram}/publish", headers=admin.headers, json={}).status_code in (200, 201)
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": s, "admin": admin, "diagram": diagram, "conn": conn}


def stream_ends_when(w, request) -> bool:
    """Opens a live viewer on a new link, runs `request(link_id)` with the log broken, and says whether the viewer's
    stream was ended by the server within a few seconds."""
    s, admin, diagram, conn = w["s"], w["admin"], w["diagram"], w["conn"]
    made = s.client.post(f"/diagrams/{diagram}/share-links", headers=admin.headers, json={"live": True})
    assert made.status_code == 201
    link_id, token = made.json()["id"], made.json()["token"]
    timeout = httpx.Timeout(10, read=5)
    with httpx.Client(base_url=s.base_url, timeout=timeout) as viewer:
        with viewer.stream("GET", f"/s/{token}/events") as stream:
            assert stream.status_code == 200
            conn.execute("ALTER TABLE audit_log RENAME TO audit_log_away")
            try:
                request(link_id)
            finally:
                conn.execute("ALTER TABLE audit_log_away RENAME TO audit_log")
            try:
                for _ in stream.iter_raw():
                    pass
            except httpx.ReadTimeout:
                return False
            return True


class TestALinkChangeReachesLiveViewersEvenWhenItsLogRowFails:
    def test_on_revoke_by_the_owner(self, world):
        w = world
        assert stream_ends_when(
            w,
            lambda link: w["s"].client.delete(
                f"/diagrams/{w['diagram']}/share-links/{link}", headers=w["admin"].headers
            ),
        )

    def test_on_a_change_of_access(self, world):
        w = world
        assert stream_ends_when(
            w,
            lambda link: w["s"].client.patch(
                f"/diagrams/{w['diagram']}/share-links/{link}",
                headers=w["admin"].headers,
                json={"access": "signed_in"},
            ),
        )

    def test_on_regenerate(self, world):
        w = world
        assert stream_ends_when(
            w,
            lambda link: w["s"].client.post(
                f"/diagrams/{w['diagram']}/share-links/{link}/regenerate", headers=w["admin"].headers
            ),
        )

    def test_on_revoke_by_an_admin(self, world):
        w = world
        assert stream_ends_when(
            w,
            lambda link: w["s"].client.delete(
                f"/admin/diagrams/{w['diagram']}/share-links/{link}", headers=w["admin"].headers
            ),
        )
