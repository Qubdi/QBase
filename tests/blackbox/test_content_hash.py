"""Port of node-reference:server/test/content-hash.test.ts (9 cases), black-box.

The stored content hash: sha256 of the stable JSON of {title, content} (keys sorted, the content's top-level
updatedAt left out), kept in diagrams.content_hash and copied into each snapshot.

Replacement (every case that counted hash calls): Node mocked lib/hash.js and counted calls of the hashing functions.
That is white-box; over HTTP and SQL the same facts are checked through the stored column:
  - "worked out once per save / when published / by the reply": the column holds the right hash right after the call
    (a rename alone leaves it NULL, so a filled column proves something worked it out); the exact call count of 1
    cannot be seen.
  - "not worked out again by a read / by the publish": the column is set to a sentinel (a valid-looking hash that is
    wrong), the call is made, and the sentinel must come back untouched (a read or publish that hashed again would
    store or copy the real one). The real hash is put back afterwards, so the next case sees what Node's saw.
The reference hash is computed here the way node-reference:server/src/lib/hash.ts (diagramHash) does it.
One app for the file (beforeAll -> module_session).
"""

from __future__ import annotations

import hashlib
import json

import pytest

from helpers import SAMPLE_CONTENT, Session

SENTINEL = "f" * 64


def stable(value) -> str:
    """lib/hash.ts stableStringify: compact JSON with object keys sorted recursively."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def diagram_hash(title: str, content) -> str:
    """lib/hash.ts diagramHash: the top-level updatedAt of an object content is ignored."""
    body = content
    if isinstance(content, dict):
        body = {k: v for k, v in content.items() if k != "updatedAt"}
    return hashlib.sha256(stable({"title": title, "content": body}).encode()).hexdigest()


@pytest.fixture(scope="module")
def world(module_session: Session, database_url: str):
    import psycopg

    s = module_session
    owner = s.register_user("owner@example.com")
    diagram_id = s.create_diagram(owner, "Shop")
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"owner": owner, "id": diagram_id, "conn": conn}


def get(s: Session, w: dict):
    return s.client.get(f"/diagrams/{w['id']}", headers=w["owner"].headers)


def row(w: dict) -> dict:
    cur = w["conn"].execute("select title, content, content_hash from diagrams where id = %s", (w["id"],))
    title, content, content_hash = cur.fetchone()
    return {"title": title, "content": content, "content_hash": content_hash}


def put(s: Session, w: dict, changes: dict):
    return s.client.put(
        f"/diagrams/{w['id']}", headers=w["owner"].headers, json=s.with_base(w["owner"], w["id"], changes)
    )


def publish(s: Session, w: dict):
    return s.client.post(f"/diagrams/{w['id']}/publish", headers=w["owner"].headers, json={})


def latest_snapshot(w: dict) -> dict:
    cur = w["conn"].execute(
        "select title, content, content_hash from snapshots where diagram_id = %s order by version desc limit 1",
        (w["id"],),
    )
    title, content, content_hash = cur.fetchone()
    return {"title": title, "content": content, "content_hash": content_hash}


def set_hash(w: dict, value: str | None) -> None:
    w["conn"].execute("update diagrams set content_hash = %s where id = %s", (value, w["id"]))


def restore_hash(w: dict) -> None:
    r = row(w)
    set_hash(w, diagram_hash(r["title"], r["content"]))


def read_leaves_hash_alone(s: Session, w: dict) -> None:
    """Node: callsDuring(get) is 0. Here: with a wrong hash stored, a read neither works out nor replaces it."""
    set_hash(w, SENTINEL)
    assert get(s, w).status_code == 200
    assert row(w)["content_hash"] == SENTINEL
    restore_hash(w)


class TestTheStoredContentHash:
    """describe('the stored content hash')"""

    def test_is_worked_out_when_the_diagram_is_created(self, module_session, world):
        created = row(world)
        assert created["content_hash"] == diagram_hash(created["title"], created["content"])

    def test_is_not_worked_out_again_by_reading_the_diagram_published_or_not(self, module_session, world):
        s = module_session
        read_leaves_hash_alone(s, world)
        assert publish(s, world).status_code == 201
        read_leaves_hash_alone(s, world)
        read_leaves_hash_alone(s, world)

    def test_is_worked_out_once_per_save_of_new_content_and_the_reply_does_not_repeat_it(
        self, module_session, world
    ):
        s = module_session
        content = {**SAMPLE_CONTENT, "name": "Shop, edited"}
        # the save itself leaves a hash that matches what it stored (a count of exactly 1 is not visible)
        set_hash(world, None)
        assert put(s, world, {"content": content}).status_code == 200
        saved = row(world)
        assert saved["content_hash"] == diagram_hash(saved["title"], saved["content"])
        read_leaves_hash_alone(s, world)

    def test_follows_a_new_title_saved_together_with_new_content(self, module_session, world):
        s = module_session
        put(s, world, {"title": "Renamed shop", "content": {**SAMPLE_CONTENT, "name": "Again"}})
        saved = row(world)
        assert saved["title"] == "Renamed shop"
        assert saved["content_hash"] == diagram_hash("Renamed shop", saved["content"])

    def test_after_a_rename_alone_is_worked_out_once_by_the_reply_and_not_by_later_reads(
        self, module_session, world
    ):
        s = module_session
        # the hash is only needed to compare with a published version
        assert publish(s, world).status_code == 201
        # content is not part of the request, so the save cannot hash it; the
        # reply (which compares with the published version) does, and stores it
        assert put(s, world, {"title": "Only the title"}).status_code == 200
        filled = row(world)
        assert filled["content_hash"] == diagram_hash("Only the title", filled["content"])
        read_leaves_hash_alone(s, world)

    def test_is_filled_in_for_a_diagram_saved_before_it_existed(self, module_session, world):
        s = module_session
        set_hash(world, None)
        assert get(s, world).status_code == 200
        filled = row(world)
        assert filled["content_hash"] is not None
        assert filled["content_hash"] == diagram_hash(filled["title"], filled["content"])
        read_leaves_hash_alone(s, world)

    def test_is_reused_to_publish_nothing_is_hashed_again_once_a_save_has_stored_it(self, module_session, world):
        s = module_session
        put(s, world, {"content": {**SAMPLE_CONTENT, "name": "Ready to publish"}})
        # a hash is stored: the publish copies it as it is (a wrong one comes out unchanged)
        set_hash(world, SENTINEL)
        assert publish(s, world).status_code == 201
        snapshot = latest_snapshot(world)
        assert snapshot["content_hash"] == SENTINEL
        assert snapshot["content_hash"] == row(world)["content_hash"]
        restore_hash(world)

    def test_is_worked_out_once_for_a_diagram_that_has_none_stored_when_it_is_published(
        self, module_session, world
    ):
        s = module_session
        put(s, world, {"content": {**SAMPLE_CONTENT, "name": "No stored hash"}})
        set_hash(world, None)
        assert publish(s, world).status_code == 201
        published = latest_snapshot(world)
        assert published["content_hash"] == diagram_hash(published["title"], published["content"])
        assert get(s, world).json()["unpublishedChanges"] is False

    def test_still_tells_whether_there_is_anything_to_publish(self, module_session, world):
        s = module_session
        publish(s, world)
        assert get(s, world).json()["unpublishedChanges"] is False
        put(s, world, {"content": {**SAMPLE_CONTENT, "name": "After publish"}})
        assert get(s, world).json()["unpublishedChanges"] is True
