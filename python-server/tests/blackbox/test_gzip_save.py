"""Port of node-reference:server/test/gzip-save.test.ts (7 cases), black-box.

A browser cap on a request sent as the page closes is 64 KiB, so the editor gzips a larger final save. The server
inflates it, up to the diagram limit.

Replacement: Node built the app with diagramBodyLimit 64 KiB; the setting (DIAGRAM_BODY_LIMIT_MB) has a minimum of
1 MiB, so LIMIT is 1 MiB here and the oversized inputs are scaled to it (the bomb is still 2 MiB of one letter, which
gzips to a couple of kilobytes and inflates past the limit; the plain body is still twice the limit). The 40 KiB note
of the first case stays: it is still larger than bodyLimit (BODY_LIMIT_KB=2, Node's 2 * 1024), so only the diagram
limit lets it through. One app for the file (beforeAll -> module_session).
"""

from __future__ import annotations

import gzip
import json

import pytest

from helpers import SAMPLE_CONTENT, Session

LIMIT = 1024 * 1024
pytestmark = pytest.mark.config(BODY_LIMIT_KB=2, DIAGRAM_BODY_LIMIT_MB=1)


@pytest.fixture(scope="module")
def world(module_session: Session) -> dict:
    s = module_session
    owner = s.register_user("gz@example.com")
    diagram_id = s.create_diagram(owner)
    return {"owner": owner, "id": diagram_id}


def current(s: Session, world: dict) -> str:
    return s.client.get(f"/diagrams/{world['id']}", headers=world["owner"].headers).json()["updatedAt"]


def put(s: Session, world: dict, body: bytes, encoding: str | None = "gzip"):
    headers = {**world["owner"].headers, "content-type": "application/json"}
    if encoding:
        headers["content-encoding"] = encoding
    return s.client.request("PUT", f"/diagrams/{world['id']}", headers=headers, content=body)


def as_json(s: Session, world: dict, content: dict) -> bytes:
    return json.dumps({"content": content, "baseUpdatedAt": current(s, world)}).encode()


class TestAGzippedDiagramSave:
    """describe('a gzipped diagram save')"""

    def test_is_inflated_and_saved_like_any_other_body(self, module_session, world):
        s = module_session
        content = {**SAMPLE_CONTENT, "note": "a" * (40 * 1024)}
        res = put(s, world, gzip.compress(as_json(s, world, content)))
        assert res.status_code == 200
        read = s.client.get(f"/diagrams/{world['id']}", headers=world["owner"].headers)
        assert len(read.json()["content"]["note"]) == 40 * 1024

    def test_refuses_a_small_file_that_inflates_past_the_limit(self, module_session, world):
        s = module_session
        # 2 MiB of one letter gzips to a couple of kilobytes
        bomb = gzip.compress(as_json(s, world, {**SAMPLE_CONTENT, "note": "a" * (2 * 1024 * 1024)}))
        assert len(bomb) < LIMIT
        res = put(s, world, bomb)
        assert res.status_code == 413

    def test_refuses_a_body_that_is_not_gzip(self, module_session, world):
        s = module_session
        res = put(s, world, as_json(s, world, SAMPLE_CONTENT))
        assert res.status_code == 400

    def test_refuses_a_gzip_body_that_is_cut_short(self, module_session, world):
        s = module_session
        whole = gzip.compress(as_json(s, world, SAMPLE_CONTENT))
        res = put(s, world, whole[: len(whole) - 8])
        assert res.status_code == 400

    def test_refuses_an_encoding_it_does_not_know(self, module_session, world):
        s = module_session
        res = put(s, world, as_json(s, world, SAMPLE_CONTENT), "br")
        assert res.status_code == 415

    def test_leaves_a_plain_body_alone(self, module_session, world):
        s = module_session
        res = put(s, world, as_json(s, world, {**SAMPLE_CONTENT, "name": "plain"}), None)
        assert res.status_code == 200
        assert res.json()["id"] == world["id"]

    def test_still_holds_a_plain_body_to_the_limit(self, module_session, world):
        s = module_session
        res = put(
            s,
            world,
            json.dumps(
                {"content": {**SAMPLE_CONTENT, "note": "a" * (LIMIT * 2)}, "baseUpdatedAt": current(s, world)}
            ).encode(),
            None,
        )
        assert res.status_code == 413
