"""Port of node-reference:server/test/publish-limit.test.ts (2 cases), black-box.

PUBLISH_RATE_LIMIT is 20 versions a minute per user (node-reference:server/src/diagrams/routes.ts); Node imported the constant, here
it is a literal. One app for the file (beforeAll -> module_session).
"""

from __future__ import annotations

import pytest

from helpers import Session

PUBLISH_RATE_LIMIT = 20  # node-reference:server/src/diagrams/routes.ts


@pytest.fixture(scope="module")
def world(module_session: Session) -> dict:
    s = module_session
    owner = s.register_user("pub-a@example.com")
    other = s.register_user("pub-b@example.com")
    return {
        "owner": owner,
        "other": other,
        "id": s.create_diagram(owner),
        "other_id": s.create_diagram(other),
    }


def publish(s: Session, user, diagram: str):
    return s.client.post(
        f"/diagrams/{diagram}/publish", headers={**user.headers, "content-type": "application/json"}, content=b"{}"
    )


class TestPublishingAVersion:
    """describe('publishing a version')"""

    def test_is_held_to_a_few_a_minute_for_each_user_and_one_user_does_not_use_up_anothers(
        self, module_session, world
    ):
        s = module_session
        for _ in range(PUBLISH_RATE_LIMIT):
            assert publish(s, world["owner"], world["id"]).status_code == 201
        over = publish(s, world["owner"], world["id"])
        assert over.status_code == 429
        assert over.headers.get("retry-after") is not None
        assert publish(s, world["other"], world["other_id"]).status_code == 201

    def test_turns_away_someone_who_is_not_signed_in_before_it_counts_anything(self, module_session, world):
        res = module_session.client.post(
            f"/diagrams/{world['id']}/publish", headers={"content-type": "application/json"}, content=b"{}"
        )
        assert res.status_code == 401
