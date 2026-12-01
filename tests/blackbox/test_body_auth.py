"""Port of node-reference:server/test/body-auth.test.ts (4 cases), black-box.

The session is checked before the body is read: someone with no session cannot make the server buffer and parse a
diagram-sized body.

Node set bodyLimit 2 KB and diagramBodyLimit 64 KB. The environment settings only go down to 1 MB for the diagram
limit (DIAGRAM_BODY_LIMIT_MB, minimum 1), so the diagram limit here is 1 MB and the over-limit body is 2 MB (still
over both limits, as Node's 200 KB was over 64 KB).
"""

from __future__ import annotations

import json

import pytest

pytestmark = pytest.mark.config(BODY_LIMIT_KB=2, DIAGRAM_BODY_LIMIT_MB=1)

NIL = "00000000-0000-0000-0000-000000000000"


class TestDiagramBodyFromSomeoneNotSignedIn:
    """describe('a diagram body from someone who is not signed in')"""

    def test_is_answered_401_even_when_the_body_is_not_valid_json(self, module_session):
        res = module_session.client.post(
            "/diagrams", headers={"content-type": "application/json"}, content="{ this is not json"
        )
        assert res.status_code == 401

    def test_is_answered_401_not_413_when_the_body_is_over_the_limit(self, module_session):
        res = module_session.client.put(
            f"/diagrams/{NIL}",
            headers={"content-type": "application/json"},
            content=json.dumps({"pad": "a" * (2 * 1024 * 1024)}),
        )
        assert res.status_code == 401

    def test_does_not_inflate_a_gzip_body(self, module_session):
        res = module_session.client.put(
            f"/diagrams/{NIL}",
            headers={"content-type": "application/json", "content-encoding": "gzip"},
            content=b"not gzip at all",
        )
        assert res.status_code == 401

    def test_with_a_made_up_cookie_is_also_answered_401_before_the_body(self, module_session):
        res = module_session.client.post(
            "/diagrams",
            headers={"content-type": "application/json", "cookie": "qbase_session=junk"},
            content="{ nope",
        )
        assert res.status_code == 401
