"""Port of node-reference:server/test/share-token-copy.test.ts (3 cases): copying an active share link again. Black-box.

Node passed connectionKey 'a-test-key-of-16-chars'; here CONNECTION_KEY is 32 characters (the environment minimum).
"without a key" is the default target: CONNECTION_KEY is not set (the harness only sets SECRETS_KEY).
"""

from __future__ import annotations

import pytest

from helpers import Session

KEY = "a-test-key-of-32-characters-long!"


def make_link(s: Session, owner, diagram_id: str) -> dict:
    res = s.client.post(f"/diagrams/{diagram_id}/share-links", headers=owner.headers, json={})
    assert res.status_code == 201, res.text
    return res.json()


def listing(s: Session, owner, diagram_id: str) -> list[dict]:
    return s.client.get(f"/diagrams/{diagram_id}/share-links", headers=owner.headers).json()


def token_of(rows: list[dict], link_id: str):
    return next((r.get("token") for r in rows if r["id"] == link_id), None)


class TestCopyingAnActiveShareLinkAgain:
    pytestmark = pytest.mark.config(CONNECTION_KEY=KEY)

    def test_lists_the_token_of_an_active_link_and_a_regenerated_one_replaces_it(self, session: Session):
        owner = session.register_user("owner@example.com")
        diagram_id = session.create_diagram(owner)
        made = make_link(session, owner, diagram_id)
        assert token_of(listing(session, owner, diagram_id), made["id"]) == made["token"]

        again = session.client.post(
            f"/diagrams/{diagram_id}/share-links/{made['id']}/regenerate", headers=owner.headers
        ).json()
        assert again["token"] != made["token"]
        assert token_of(listing(session, owner, diagram_id), made["id"]) == again["token"]

    def test_forgets_the_token_once_the_link_is_revoked(self, session: Session):
        owner = session.register_user("owner@example.com")
        diagram_id = session.create_diagram(owner)
        made = make_link(session, owner, diagram_id)
        session.client.delete(f"/diagrams/{diagram_id}/share-links/{made['id']}", headers=owner.headers)
        assert token_of(listing(session, owner, diagram_id), made["id"]) is None


class TestWithoutAKey:
    def test_shows_the_token_only_once_as_before(self, session: Session):
        owner = session.register_user("owner@example.com")
        diagram_id = session.create_diagram(owner)
        made = make_link(session, owner, diagram_id)
        assert made["token"]
        rows = listing(session, owner, diagram_id)
        assert rows[0].get("token") is None
