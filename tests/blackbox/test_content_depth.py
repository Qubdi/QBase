"""Port of node-reference:server/test/content-depth.test.ts (4 cases), black-box.

Node's first two cases called exceedsDepth (lib/depth.ts) directly; no route carries a bare value, so they become
the nearest route-level inputs. MAX_CONTENT_DEPTH is 100 (node-reference:server/src/diagrams/routes.ts): the depth of a content
object is counted with the content itself as level 1. Replacements:
  - 'counts levels of objects and arrays, not their size' -> a diagram saved with content nested to exactly 100 levels
    is accepted, 101 levels is refused with 400, and an array of 1000 elements (size, one level) is accepted. The
    function's own small limits (3 and 2) cannot be set over HTTP; the boundary of the real limit takes their place.
  - 'handles a depth that would overflow recursion' -> the same 200_000-level nesting, sent as the content of a save,
    answers 400 (the function's `true` is the route's 400). The body is built as text, like Node's deepBody.
One app for the file (beforeAll -> module_session).
"""

from __future__ import annotations

import pytest

from helpers import Session

MAX_CONTENT_DEPTH = 100  # node-reference:server/src/diagrams/routes.ts

JSON_HEADERS = {"content-type": "application/json"}


def nested_text(depth: int) -> str:
    """JSON text of `depth` nested arrays around a leaf (built as text: stringifying it would overflow)."""
    return "[" * depth + '"leaf"' + "]" * depth


def content_with_depth(total: int) -> str:
    """A content object whose nesting is `total` levels: the object itself is level 1, `tables` level 2 and on."""
    return '{"tables":' + nested_text(total - 1) + "}"


def deep_body(extra: str) -> str:
    """The request body as text: stringifying a structure this deep would itself overflow."""
    return '{' + extra + '"content":{"tables":[' + "[" * 5000 + '"x"' + "]" * 5000 + "]}}"


@pytest.fixture(scope="module")
def world(module_session: Session) -> dict:
    s = module_session
    user = s.register_user("admin@example.com")
    return {"user": user}


class TestExceedsDepth:
    """describe('exceedsDepth'), observed through the saves that apply it"""

    def test_counts_levels_of_objects_and_arrays_not_their_size(self, module_session, world):
        s = module_session
        user = world["user"]
        project_id = s.project_for()

        def create(content_text: str):
            return s.client.post(
                "/diagrams",
                headers={**user.headers, **JSON_HEADERS},
                content=f'{{"title":"Depth","projectId":"{project_id}","content":{content_text}}}',
            )

        assert create(content_with_depth(MAX_CONTENT_DEPTH)).status_code == 201
        assert create(content_with_depth(MAX_CONTENT_DEPTH + 1)).status_code == 400
        assert create('{"tables":[' + ",".join(["1"] * 1000) + "]}").status_code == 201

    def test_handles_a_depth_that_would_overflow_recursion(self, module_session, world):
        s = module_session
        user = world["user"]
        project_id = s.project_for()
        res = s.client.post(
            "/diagrams",
            headers={**user.headers, **JSON_HEADERS},
            content=f'{{"title":"Deep","projectId":"{project_id}","content":{{"tables":{nested_text(200_000)}}}}}',
        )
        assert res.status_code == 400


class TestADiagramNestedFarTooDeep:
    """describe('a diagram nested far too deep')"""

    def test_is_refused_with_400_on_create_not_500(self, module_session, world):
        s = module_session
        project_id = s.project_for()
        res = s.client.post(
            "/diagrams",
            headers={**world["user"].headers, **JSON_HEADERS},
            content=deep_body(f'"title":"Deep","projectId":"{project_id}",'),
        )
        assert res.status_code == 400

    def test_is_refused_with_400_on_update(self, module_session, world):
        s = module_session
        diagram_id = s.create_diagram(world["user"], "Fine")
        # the real copy this save is based on, so the only fault is the depth
        current = s.client.get(f"/diagrams/{diagram_id}", headers=world["user"].headers).json()["updatedAt"]
        res = s.client.put(
            f"/diagrams/{diagram_id}",
            headers={**world["user"].headers, **JSON_HEADERS},
            content=deep_body(f'"baseUpdatedAt":"{current}",'),
        )
        assert res.status_code == 400
        assert "deeper than" in res.text, res.text
