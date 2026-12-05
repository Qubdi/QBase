"""Port of node-reference:server/test/snapshots.test.ts (20 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. The first two blocks
each had their own app in a `beforeAll`; here they share the file's `module_session`, and the second block wipes
the tables and the helper state again first (what a second `createTestApp()` did).

Replacements:
  - `createTestApp({ snapshotKeep: N })` -> `@pytest.mark.config(SNAPSHOT_KEEP="N")` (node-reference:server/src/config.ts).
  - the audit rows were read through drizzle (`ctx.db.select().from(auditLog)`) -> SQL through `database_url`.
  - "the maintenance job trims diagrams published before the limit existed" called `pruneSnapshots(db, 0)` and
    `pruneSnapshots(db, 2)` directly. The job runs once when the server starts (node-reference:server/src/maintenance.ts,
    startMaintenance, then hourly), so the test publishes under SNAPSHOT_KEEP=0, then starts the target again
    on the same database with SNAPSHOT_KEEP=0 (nothing may go) and with SNAPSHOT_KEEP=2 (the run removes 4), and
    reads the row counts back. The first start is told apart from the running one by an extra LOG_LEVEL setting
    (the harness reuses a server for identical settings), which changes nothing else. The return values 0 and 4
    become the row counts before and after.
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser

def publish(s: Session, u: TestUser | None, note: str | None = None, diagram_id: str = ""):
    return s.client.post(
        f"/diagrams/{diagram_id}/publish",
        headers=u.headers if u else {},
        json={} if note is None else {"note": note},
    )


def get(s: Session, u: TestUser, diagram_id: str):
    return s.client.get(f"/diagrams/{diagram_id}", headers=u.headers)


def edit(s: Session, u: TestUser, patch: dict, diagram_id: str):
    return s.client.put(f"/diagrams/{diagram_id}", headers=u.headers, json=s.with_base(u, diagram_id, patch))


def versions_of(s: Session, u: TestUser, diagram_id: str, client=None) -> list[int]:
    res = (client or s.client).get(f"/diagrams/{diagram_id}/versions", headers=u.headers)
    return [v["version"] for v in res.json()]


class Ctx:
    s: Session
    owner: TestUser
    editor: TestUser
    viewer: TestUser
    stranger: TestUser
    id: str


@pytest.fixture
def snap(session: Session) -> Ctx:
    """People and one diagram for each test, on an emptied database: no test relies on what another published."""
    c = Ctx()
    s = c.s = session
    c.owner = s.register_user("owner@example.com")
    c.editor = s.register_user("editor@example.com")
    c.viewer = s.register_user("viewer@example.com")
    c.stranger = s.register_user("stranger@example.com")
    c.id = s.create_diagram(c.owner)
    for u, role in ((c.editor, "editor"), (c.viewer, "viewer")):
        s.grant(u, role)
    return c


def publish_v1(snap: Ctx) -> None:
    res = publish(snap.s, snap.editor, "first cut", snap.id)
    assert res.status_code == 201 and res.json()["version"] == 1


def publish_v2(snap: Ctx) -> None:
    """Version 1, then the owner renames the diagram, edits its content and publishes version 2."""
    publish_v1(snap)
    edit(snap.s, snap.owner, {"title": "Renamed", "content": {**SAMPLE_CONTENT, "name": "Edited"}}, snap.id)
    res = publish(snap.s, snap.owner, "second", snap.id)
    assert res.status_code == 201 and res.json()["version"] == 2


class TestPublishedSnapshots:
    """describe('published snapshots')"""

    def test_shows_viewers_nothing_before_anything_is_published(self, snap):
        res = get(snap.s, snap.viewer, snap.id)
        assert res.status_code == 404
        assert res.json() == {"error": "not_published"}

    def test_reports_unpublished_changes_to_writers_before_the_first_publish(self, snap):
        res = get(snap.s, snap.owner, snap.id)
        assert res.json()["publishedVersion"] is None
        assert res.json()["unpublishedChanges"] is True

    def test_blocks_viewers_and_strangers_from_publishing(self, snap):
        assert publish(snap.s, snap.viewer, diagram_id=snap.id).status_code == 403
        assert publish(snap.s, snap.stranger, diagram_id=snap.id).status_code == 404
        assert get(snap.s, snap.owner, snap.id).json()["publishedVersion"] is None

    def test_requires_login_to_publish(self, snap):
        res = snap.s.client.post(f"/diagrams/{snap.id}/publish")
        assert res.status_code == 401

    def test_lets_an_editor_publish_v1_with_a_note(self, snap):
        res = publish(snap.s, snap.editor, "first cut", snap.id)
        assert res.status_code == 201
        assert res.json()["version"] == 1
        assert res.json()["note"] == "first cut"
        owned = get(snap.s, snap.owner, snap.id)
        assert owned.json()["publishedVersion"] == 1
        assert owned.json()["unpublishedChanges"] is False

    def test_keeps_viewers_on_the_snapshot_while_editors_keep_changing_the_working_copy(self, snap):
        publish_v1(snap)
        edit(snap.s, snap.owner, {"title": "Renamed", "content": {**SAMPLE_CONTENT, "name": "Edited"}}, snap.id)
        writer = get(snap.s, snap.owner, snap.id)
        assert writer.json()["title"] == "Renamed"
        assert writer.json()["unpublishedChanges"] is True

        seen = get(snap.s, snap.viewer, snap.id)
        assert seen.json()["title"] == "My diagram"
        assert seen.json()["content"] == SAMPLE_CONTENT
        assert seen.json()["publishedVersion"] == 1

        listing = snap.s.client.get("/diagrams", headers=snap.viewer.headers)
        assert listing.json()[0]["title"] == "My diagram"

    def test_shows_the_new_content_to_viewers_only_after_the_next_publish(self, snap):
        publish_v1(snap)
        edit(snap.s, snap.owner, {"title": "Renamed", "content": {**SAMPLE_CONTENT, "name": "Edited"}}, snap.id)
        assert get(snap.s, snap.viewer, snap.id).json()["title"] == "My diagram"  # not before
        res = publish(snap.s, snap.owner, "second", snap.id)
        assert res.json()["version"] == 2
        seen = get(snap.s, snap.viewer, snap.id)
        assert seen.json()["title"] == "Renamed"
        assert seen.json()["content"]["name"] == "Edited"
        assert get(snap.s, snap.owner, snap.id).json()["unpublishedChanges"] is False

    def test_is_not_fooled_by_key_order_or_a_bare_updatedat_bump(self, snap):
        publish_v2(snap)  # v2 content was { ...sampleContent, name: 'Edited' } with title 'Renamed'
        reordered = {
            "tables": SAMPLE_CONTENT["tables"],
            "updatedAt": "2030-01-01T00:00:00.000Z",
            "name": "Edited",
            "databaseType": SAMPLE_CONTENT["databaseType"],
            "id": SAMPLE_CONTENT["id"],
        }
        edit(snap.s, snap.owner, {"content": reordered}, snap.id)
        assert get(snap.s, snap.owner, snap.id).json()["unpublishedChanges"] is False

        edit(snap.s, snap.owner, {"content": {**reordered, "name": "Really edited"}}, snap.id)
        assert get(snap.s, snap.owner, snap.id).json()["unpublishedChanges"] is True
        edit(snap.s, snap.owner, {"content": reordered}, snap.id)
        assert get(snap.s, snap.owner, snap.id).json()["unpublishedChanges"] is False

    def test_lists_and_fetches_versions_for_any_member_newest_first(self, snap):
        s = snap.s
        publish_v2(snap)
        listing = s.client.get(f"/diagrams/{snap.id}/versions", headers=snap.viewer.headers)
        assert listing.status_code == 200
        assert [v["version"] for v in listing.json()] == [2, 1]
        # who published is for people who can edit, so a viewer gets no email
        assert listing.json()[1]["version"] == 1
        assert listing.json()[1]["note"] == "first cut"
        assert listing.json()[1]["publishedBy"] is None
        assert "@" not in listing.text
        assert "content" not in listing.json()[0]
        as_editor = s.client.get(f"/diagrams/{snap.id}/versions", headers=snap.editor.headers)
        assert as_editor.json()[1]["publishedBy"] == "editor@example.com"

        one = s.client.get(f"/diagrams/{snap.id}/versions/1", headers=snap.viewer.headers)
        assert one.json()["content"] == SAMPLE_CONTENT
        assert one.json()["title"] == "My diagram"

    def test_404s_for_unknown_versions_and_for_strangers(self, snap):
        s = snap.s
        missing = s.client.get(f"/diagrams/{snap.id}/versions/99", headers=snap.viewer.headers)
        assert missing.status_code == 404
        nope = s.client.get(f"/diagrams/{snap.id}/versions", headers=snap.stranger.headers)
        assert nope.status_code == 404
        bad = s.client.get(f"/diagrams/{snap.id}/versions/abc", headers=snap.viewer.headers)
        assert bad.status_code == 400

    def test_offers_no_way_to_delete_a_version(self, snap):
        s = snap.s
        publish_v2(snap)
        res = s.client.delete(f"/diagrams/{snap.id}/versions/1", headers=snap.owner.headers)
        assert res.status_code == 404
        listing = s.client.get(f"/diagrams/{snap.id}/versions", headers=snap.owner.headers)
        assert len(listing.json()) == 2

    def test_numbers_concurrent_publishes_without_gaps_or_duplicates(self, snap):
        s = snap.s
        fresh = s.create_diagram(snap.owner, "Race")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: publish(s, snap.owner, None, fresh), range(8)))
        assert all(r.status_code == 201 for r in results)
        versions = sorted(r.json()["version"] for r in results)
        assert versions == [1, 2, 3, 4, 5, 6, 7, 8]

    def test_audits_publishes(self, snap, db):
        publish_v2(snap)
        rows = db.execute(
            "select id from audit_log where diagram_id = %s and action = 'diagram.publish'", (snap.id,)
        ).fetchall()
        assert len(rows) == 2

    def test_deletes_snapshots_together_with_the_diagram(self, snap):
        s = snap.s
        tmp = s.create_diagram(snap.owner, "Temp")
        publish(s, snap.owner, None, tmp)
        s.client.delete(f"/diagrams/{tmp}", headers=snap.owner.headers)
        res = s.client.get(f"/diagrams/{tmp}/versions", headers=snap.owner.headers)
        assert res.status_code == 404


@pytest.fixture
def ap(session: Session) -> Ctx:
    c = Ctx()
    s = c.s = session
    c.owner = s.register_user("owner@example.com")
    c.viewer = s.register_user("viewer@example.com")
    c.id = s.create_diagram(c.owner)
    s.grant(c.viewer, "viewer")
    return c


class TestAutoPublish:
    """describe('auto-publish')"""

    def versions(self, ap: Ctx) -> list:
        return ap.s.client.get(f"/diagrams/{ap.id}/versions", headers=ap.owner.headers).json()

    def test_is_off_by_default(self, ap):
        ap.s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"title": "A"})
        assert len(self.versions(ap)) == 0

    def test_publishes_on_every_real_change_once_enabled_and_only_then(self, ap):
        s = ap.s
        s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"title": "A"})
        assert len(self.versions(ap)) == 0
        on = s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"autoPublish": True})
        assert on.json()["autoPublish"] is True
        assert len(self.versions(ap)) == 1

        def save(title: str):
            return s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"title": title})

        save("B")
        assert len(self.versions(ap)) == 2
        save("B")
        assert len(self.versions(ap)) == 2

        seen = s.client.get(f"/diagrams/{ap.id}", headers=ap.viewer.headers)
        assert seen.json()["title"] == "B"
        assert seen.json()["publishedVersion"] == 2

    def test_stops_publishing_when_disabled_again(self, ap):
        s = ap.s
        s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"autoPublish": True})
        s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"title": "B"})
        assert len(self.versions(ap)) == 2
        s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"autoPublish": False})
        s.client.put(f"/diagrams/{ap.id}", headers=ap.owner.headers, json={"title": "C"})
        assert len(self.versions(ap)) == 2


class TestSnapshotRetention:
    """describe('snapshot retention')"""

    @pytest.mark.config(SNAPSHOT_KEEP="3")
    def test_keeps_only_the_newest_n_versions_as_new_ones_are_published(self, session: Session):
        owner = session.register_user("owner@example.com")
        id = session.create_diagram(owner)
        for i in range(1, 6):
            session.client.put(f"/diagrams/{id}", headers=owner.headers, json={"title": f"Edit {i}"})
            assert publish(session, owner, None, id).status_code == 201
        assert versions_of(session, owner, id) == [5, 4, 3]
        # numbering goes on from the newest, not from the count left
        session.client.put(f"/diagrams/{id}", headers=owner.headers, json={"title": "Edit 6"})
        assert publish(session, owner, None, id).json()["version"] == 6

    @pytest.mark.config(SNAPSHOT_KEEP="0")
    def test_keeps_every_version_when_the_limit_is_0(self, session: Session):
        owner = session.register_user("owner@example.com")
        id = session.create_diagram(owner)
        for i in range(1, 5):
            session.client.put(f"/diagrams/{id}", headers=owner.headers, json={"title": f"Edit {i}"})
            publish(session, owner, None, id)
        assert versions_of(session, owner, id) == [4, 3, 2, 1]

    @pytest.mark.config(SNAPSHOT_KEEP="0")
    def test_the_maintenance_job_trims_diagrams_published_before_the_limit_existed(
        self, session: Session, start_target, db
    ):
        owner = session.register_user("owner@example.com")
        a = session.create_diagram(owner, "A")
        b = session.create_diagram(owner, "B")
        for id in (a, b):
            for i in range(1, 5):
                session.client.put(f"/diagrams/{id}", headers=owner.headers, json={"title": f"{id} {i}"})
                publish(session, owner, None, id)

        def count() -> int:
            return db.execute("select count(*) from snapshots").fetchone()[0]

        def wait_until(done, seconds: float = 30.0) -> None:
            deadline = time.monotonic() + seconds
            while time.monotonic() < deadline and not done():
                time.sleep(0.2)

        assert count() == 8
        # pruneSnapshots(db, 0) === 0: a run with the limit 0 removes nothing
        # the run's last step fills in a missing stored size: once it has, every step before it (the pruning) has run
        db.execute("update diagrams set stat_content_bytes = null where id in (%s, %s)", (a, b))
        with start_target(SNAPSHOT_KEEP="0", LOG_LEVEL="silent") as t:
            wait_until(
                lambda: db.execute("select count(*) from diagrams where stat_content_bytes is null").fetchone()[0] == 0
            )
            assert db.execute("select count(*) from diagrams where stat_content_bytes is null").fetchone()[0] == 0
            assert count() == 8
        # pruneSnapshots(db, 2) === 4: a run with the limit 2 removes 4 of the 8
        with start_target(SNAPSHOT_KEEP="2") as t:
            wait_until(lambda: count() == 4)
            assert count() == 4
            with httpx.Client(base_url=t.base_url, timeout=30) as client:
                assert versions_of(session, owner, a, client) == [4, 3]
                assert versions_of(session, owner, b, client) == [4, 3]
