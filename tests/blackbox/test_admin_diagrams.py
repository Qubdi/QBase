"""Port of node-reference:server/test/admin-diagrams.test.ts (28 cases): admin diagrams and their share links. Black-box.

Node ran the cases in order over one shared fixture (three diagrams, links in four states); here every case builds that
fixture afresh, so none depends on another.
Replacements:
  - "tells anyone watching it live": Node listened on the event bus (onLinkChanged) and saw exactly [link.id]. Here a
    real live viewer (GET /s/{token}/events) is opened and must be ended by the server. WEAKER: "exactly once" is not
    observable. Needs owner approval.
  - "two admins at the same moment": the two DELETEs go out from two threads.
  - SQL updates (expiry, lock lease, updated_at, diagram cleanup) go through psycopg.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import httpx
import psycopg
import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser

ZERO = "00000000-0000-4000-8000-000000000000"


def ago(minutes: float) -> datetime:
    return datetime.now(UTC) - timedelta(minutes=minutes)


class W:
    s: Session
    db: psycopg.Connection
    admin: TestUser
    anna: TestUser
    cara: TestUser
    billing: dict
    orders: dict
    invoices: str
    order_form: str
    draft: str

    def call(self, who: TestUser | None, method: str, url: str, payload=None):
        kw = {"json": payload} if payload is not None else {}
        return self.s.client.request(method, url, headers=who.headers if who else {}, **kw)

    def list(self, query: str = "") -> dict:
        res = self.call(self.admin, "GET", f"/admin/diagrams{query}")
        assert res.status_code == 200
        return res.json()

    def titles(self, query: str = "") -> list[str]:
        return [d["title"] for d in self.list(query)["items"]]

    def by_title(self) -> dict:
        return {d["title"]: d for d in self.list()["items"]}

    def links(self, diagram_id: str) -> list[dict]:
        res = self.call(self.admin, "GET", f"/admin/diagrams/{diagram_id}/share-links")
        assert res.status_code == 200
        return res.json()

    def make_project(self, name: str) -> dict:
        return self.call(self.admin, "POST", "/admin/projects", {"name": name}).json()

    def join(self, project: dict, who: TestUser):
        return self.call(self.admin, "PUT", f"/admin/projects/{project['id']}/members/{who.id}", {"role": "editor"})

    def create(self, who: TestUser, project: dict, title: str) -> str:
        res = self.call(who, "POST", "/diagrams", {"title": title, "content": SAMPLE_CONTENT, "projectId": project["id"]})
        assert res.status_code == 201
        return res.json()["id"]

    def share(self, who: TestUser, diagram_id: str, body: dict | None = None) -> dict:
        res = self.call(who, "POST", f"/diagrams/{diagram_id}/share-links", body or {})
        assert res.status_code == 201
        return res.json()

    def delete_diagrams(self, ids: list[str]) -> None:
        self.db.execute("delete from diagrams where id = any(%s::uuid[])", (ids,))

    def revoke_rows(self, link_id: str) -> list[dict]:
        cur = self.db.execute(
            "select user_id, meta from audit_log where action = 'share.revoke' and diagram_id = %s",
            (self.order_form,),
        )
        return [{"userId": str(u), "meta": m} for u, m in cur.fetchall() if (m or {}).get("linkId") == link_id]


@pytest.fixture
def w(session: Session, database_url: str):
    """The whole world, built again for every test: what one test publishes, locks or deletes is not there for the next."""
    s = session
    w = W()
    w.s = s
    w.admin = s.register_user("admin@example.com")
    w.anna = s.register_user("anna@example.com")
    w.cara = s.register_user("cara@example.com")
    with psycopg.connect(database_url, autocommit=True) as conn:
        w.db = conn
        w.billing = w.make_project("Billing")
        w.orders = w.make_project("Orders")
        w.join(w.billing, w.anna)
        w.join(w.orders, w.cara)

        w.invoices = w.create(w.anna, w.billing, "Invoices")
        w.order_form = w.create(w.cara, w.orders, "Order form")
        w.draft = w.create(w.anna, w.billing, "Draft")

        # Invoices: published twice, and four links in four states
        w.call(w.anna, "POST", f"/diagrams/{w.invoices}/publish", {})
        w.call(w.anna, "POST", f"/diagrams/{w.invoices}/publish", {})
        w.share(w.anna, w.invoices)  # active
        to_revoke = w.share(w.anna, w.invoices)
        w.call(w.anna, "DELETE", f"/diagrams/{w.invoices}/share-links/{to_revoke['id']}")
        to_expire = w.share(w.anna, w.invoices)
        conn.execute("update share_links set expires_at = %s where id = %s", (ago(1), to_expire["id"]))
        to_switch_off = w.share(w.anna, w.invoices)
        w.call(w.anna, "PATCH", f"/diagrams/{w.invoices}/share-links/{to_switch_off['id']}", {"access": "off"})

        # Order form: published once and being edited by cara
        w.call(w.cara, "POST", f"/diagrams/{w.order_form}/publish", {})
        w.call(w.cara, "POST", f"/diagrams/{w.order_form}/lock", {"editorId": "tab-1"})

        # Draft: never published; its lock was never renewed
        w.call(w.anna, "POST", f"/diagrams/{w.draft}/lock", {"editorId": "tab-2"})
        conn.execute("update diagram_locks set expires_at = %s where diagram_id = %s", (ago(1), w.draft))

        # a known, distinct order: newest change first
        for diagram_id, minutes in ((w.order_form, 1), (w.invoices, 2), (w.draft, 3)):
            conn.execute("update diagrams set updated_at = %s where id = %s", (ago(minutes), diagram_id))
        yield w


class TestGetAdminDiagrams:
    def test_is_for_admins_only(self, w):
        assert w.call(None, "GET", "/admin/diagrams").status_code == 401
        # even someone who owns diagrams
        assert w.call(w.anna, "GET", "/admin/diagrams").status_code == 404

    def test_lists_every_diagram_most_recently_changed_first(self, w):
        data = w.list()
        assert data["total"] == 3
        assert [d["title"] for d in data["items"]] == ["Order form", "Invoices", "Draft"]

    def test_says_where_each_lives_and_who_owns_it(self, w):
        by = w.by_title()
        assert by["Invoices"].items() >= {
            "id": w.invoices,
            "projectId": w.billing["id"],
            "projectName": "Billing",
            "projectSlug": w.billing["slug"],
            "ownerId": w.anna.id,
            "ownerEmail": "anna@example.com",
        }.items()
        assert by["Order form"].items() >= {"projectName": "Orders", "ownerEmail": "cara@example.com"}.items()

    def test_shows_the_newest_published_version_or_none(self, w):
        by = w.by_title()
        assert by["Invoices"]["publishedVersion"] == 2
        assert by["Order form"]["publishedVersion"] == 1
        assert by["Draft"]["publishedVersion"] is None
        w.call(w.anna, "POST", f"/diagrams/{w.invoices}/publish", {})
        assert w.by_title()["Invoices"]["publishedVersion"] == 3

    def test_shows_who_is_editing_now_and_ignores_a_lease_nobody_renewed(self, w):
        by = w.by_title()
        assert by["Order form"]["editingBy"] == {"userId": w.cara.id, "email": "cara@example.com"}
        # Draft has a lock row, but it ran out
        assert by["Draft"]["editingBy"] is None
        assert by["Invoices"]["editingBy"] is None
        # and it clears when they leave
        w.call(w.cara, "DELETE", f"/diagrams/{w.order_form}/lock?editorId=tab-1")
        assert next(d for d in w.list()["items"] if d["id"] == w.order_form)["editingBy"] is None
        w.call(w.cara, "POST", f"/diagrams/{w.order_form}/lock", {"editorId": "tab-1"})

    def test_counts_only_the_share_links_that_can_be_opened(self, w):
        by = w.by_title()
        # of four: one active, one revoked, one expired, one switched off
        assert by["Invoices"]["activeLinks"] == 1
        assert by["Order form"]["activeLinks"] == 0

    def test_reads_only_what_it_shows_no_content_no_token(self, w):
        import re

        res = w.call(w.admin, "GET", "/admin/diagrams")
        first = res.json()["items"][0]
        assert sorted(first.keys()) == sorted(
            [
                "activeLinks", "editingBy", "id", "ownerEmail", "ownerId", "projectId", "projectName",
                "projectSlug", "publishedVersion", "title", "updatedAt",
            ]
        )  # fmt: skip
        assert "tables" not in res.text
        assert not re.search("token", res.text, re.I)

    class TestSearchAndFilter:
        def test_finds_a_title_by_any_part_of_it_ignoring_case(self, w):
            assert w.titles("?q=INVO") == ["Invoices"]
            assert w.titles("?q=form") == ["Order form"]
            none = w.list("?q=nothing")
            assert none["items"] == []
            assert none["total"] == 0

        def test_takes_percent_and_underscore_in_a_search_as_the_characters_they_are(self, w):
            a = w.create(w.anna, w.billing, "50% done")
            b = w.create(w.anna, w.billing, "500 done")
            c = w.create(w.anna, w.billing, "snake_case")
            d = w.create(w.anna, w.billing, "snakeXcase")
            try:
                assert [x["id"] for x in w.list("?q=50%25")["items"]] == [a]
                assert [x["id"] for x in w.list("?q=snake_")["items"]] == [c]
            finally:
                w.delete_diagrams([a, b, c, d])

        def test_narrows_to_one_project(self, w):
            in_billing = w.list(f"?projectId={w.billing['id']}")
            assert in_billing["total"] == 2
            assert all(d["projectId"] == w.billing["id"] for d in in_billing["items"])
            assert w.titles(f"?projectId={w.orders['id']}") == ["Order form"]

        def test_combines_a_project_and_a_search(self, w):
            assert w.titles(f"?projectId={w.billing['id']}&q=draft") == ["Draft"]
            assert w.list(f"?projectId={w.orders['id']}&q=draft")["items"] == []

    class TestPaging:
        def test_pages_with_the_total_of_the_whole_list(self, w):
            first = w.list("?limit=2&page=1")
            second = w.list("?limit=2&page=2")
            assert first["total"] == 3
            assert [d["title"] for d in first["items"]] == ["Order form", "Invoices"]
            assert [d["title"] for d in second["items"]] == ["Draft"]
            assert second["page"] == 2
            assert w.list("?limit=2&page=3")["items"] == []

        def test_keeps_a_stable_order_when_many_were_changed_at_the_same_moment(self, w):
            same = datetime(2030, 1, 1, tzinfo=UTC)
            ids = [w.create(w.anna, w.billing, f"Same {i}") for i in range(5)]
            try:
                w.db.execute("update diagrams set updated_at = %s where id = any(%s::uuid[])", (same, ids))
                seen: list[str] = []
                for page in (1, 2, 3):
                    seen += [d["id"] for d in w.list(f"?q=Same&limit=2&page={page}")["items"]]
                assert len(set(seen)) == 5
                assert len(seen) == 5
            finally:
                w.delete_diagrams(ids)

        def test_takes_a_hundred_rows_at_most(self, w):
            assert w.call(w.admin, "GET", "/admin/diagrams?limit=100").status_code == 200
            assert w.call(w.admin, "GET", "/admin/diagrams?limit=101").status_code == 400
            assert w.call(w.admin, "GET", "/admin/diagrams?limit=0").status_code == 400

        def test_refuses_a_project_that_is_not_an_id(self, w):
            assert w.call(w.admin, "GET", "/admin/diagrams?projectId=nope").status_code == 400


class TestGetShareLinks:
    def test_lists_every_link_newest_first_with_its_state_and_never_the_address(self, w):
        import re

        all_ = w.links(w.invoices)
        assert len(all_) == 4
        assert sorted(l["status"] for l in all_) == ["active", "expired", "off", "revoked"]
        times = [datetime.fromisoformat(l["createdAt"].replace("Z", "+00:00")) for l in all_]
        assert sorted(times, reverse=True) == times
        for l in all_:
            assert sorted(l.keys()) == sorted(
                ["access", "createdAt", "createdByEmail", "createdById", "expiresAt", "id", "live", "revokedAt", "status"]
            )
            assert l["createdByEmail"] == "anna@example.com"
        res = w.call(w.admin, "GET", f"/admin/diagrams/{w.invoices}/share-links")
        assert not re.search("token", res.text, re.I)

    def test_is_an_empty_list_for_a_diagram_that_was_never_shared(self, w):
        assert w.links(w.draft) == []

    def test_keeps_a_link_whose_maker_has_been_deleted_revoked_and_without_a_name(self, w):
        dave = w.s.register_user("dave@example.com")
        w.join(w.billing, dave)
        diagram_id = w.create(dave, w.billing, "Dave diagram")
        w.share(dave, diagram_id)
        w.call(w.admin, "DELETE", f"/admin/users/{dave.id}")
        [only] = w.links(diagram_id)
        assert only["createdById"] is None
        assert only["createdByEmail"] is None
        # deleting the account ends the links it made
        assert only["status"] == "revoked"

    def test_revokes_the_links_of_an_account_that_is_disabled(self, w):
        erin = w.s.register_user("erin@example.com")
        w.join(w.billing, erin)
        diagram_id = w.create(erin, w.billing, "Erin diagram")
        link = w.share(erin, diagram_id)
        off = w.call(w.admin, "PATCH", f"/admin/users/{erin.id}", {"isActive": False})
        assert off.status_code == 200
        [only] = w.links(diagram_id)
        assert only["id"] == link["id"]
        assert only["status"] == "revoked"
        # bulk disable does the same
        frank = w.s.register_user("frank@example.com")
        w.join(w.billing, frank)
        other = w.create(frank, w.billing, "Frank diagram")
        w.share(frank, other)
        bulk = w.call(w.admin, "POST", "/admin/users/bulk", {"ids": [frank.id], "action": "disable"})
        assert bulk.status_code == 200
        assert w.links(other)[0]["status"] == "revoked"

    def test_is_for_admins_only_and_for_diagrams_that_exist(self, w):
        assert w.call(None, "GET", f"/admin/diagrams/{w.invoices}/share-links").status_code == 401
        assert w.call(w.anna, "GET", f"/admin/diagrams/{w.invoices}/share-links").status_code == 404
        assert w.call(w.admin, "GET", f"/admin/diagrams/{ZERO}/share-links").status_code == 404
        assert w.call(w.admin, "GET", "/admin/diagrams/nope/share-links").status_code == 400


class TestDeleteShareLink:
    def link_row(self, w, link_id: str) -> dict:
        return next(l for l in w.links(w.order_form) if l["id"] == link_id)

    def test_ends_the_link_its_address_stops_working_and_it_is_recorded(self, w):
        link = w.share(w.cara, w.order_form, {"access": "anyone"})
        assert w.call(None, "GET", f"/s/{link['token']}").status_code == 200

        # the admin is not a member of the project's team in any special way
        res = w.call(w.admin, "DELETE", f"/admin/diagrams/{w.order_form}/share-links/{link['id']}")

        assert res.status_code == 204
        assert w.call(None, "GET", f"/s/{link['token']}").status_code == 404
        row = self.link_row(w, link["id"])
        assert row["status"] == "revoked"
        assert row["revokedAt"] is not None
        logged = w.revoke_rows(link["id"])
        assert len(logged) == 1
        assert logged[0]["userId"] == w.admin.id
        # also says which link it was: its access and when it was made
        assert logged[0]["meta"]["linkId"] == link["id"]
        assert logged[0]["meta"]["access"] == "anyone"

    def test_tells_anyone_watching_it_live_so_they_are_cut_off(self, w):
        link = w.share(w.cara, w.order_form, {"live": True})
        with httpx.Client(base_url=w.s.base_url, timeout=httpx.Timeout(10, read=5)) as viewer:
            with viewer.stream("GET", f"/s/{link['token']}/events") as stream:
                assert stream.status_code == 200
                w.call(w.admin, "DELETE", f"/admin/diagrams/{w.order_form}/share-links/{link['id']}")
                ended = True
                try:
                    for _ in stream.iter_raw():
                        pass
                except httpx.ReadTimeout:
                    ended = False
        # the stream was closed by the server (not cut by our read timeout), and the revoke is logged once
        assert ended
        assert len(w.revoke_rows(link["id"])) == 1

    def test_records_it_once_however_often_it_is_repeated(self, w):
        link = w.share(w.cara, w.order_form)
        url = f"/admin/diagrams/{w.order_form}/share-links/{link['id']}"
        assert w.call(w.admin, "DELETE", url).status_code == 204
        first = self.link_row(w, link["id"])["revokedAt"]
        assert w.call(w.admin, "DELETE", url).status_code == 204
        assert self.link_row(w, link["id"])["revokedAt"] == first
        assert len(w.revoke_rows(link["id"])) == 1

    def test_records_it_once_when_two_admins_do_it_at_the_same_moment(self, w):
        link = w.share(w.cara, w.order_form)
        url = f"/admin/diagrams/{w.order_form}/share-links/{link['id']}"
        with ThreadPoolExecutor(2) as pool:
            a, b = list(pool.map(lambda _: w.call(w.admin, "DELETE", url), range(2)))
        assert [a.status_code, b.status_code] == [204, 204]
        assert len(w.revoke_rows(link["id"])) == 1

    def test_will_not_end_a_link_through_another_diagrams_address(self, w):
        link = w.share(w.cara, w.order_form)
        res = w.call(w.admin, "DELETE", f"/admin/diagrams/{w.invoices}/share-links/{link['id']}")
        assert res.status_code == 404
        assert self.link_row(w, link["id"])["status"] == "active"

    def test_is_for_admins_only_even_for_the_diagrams_own_editor(self, w):
        link = w.share(w.cara, w.order_form)
        url = f"/admin/diagrams/{w.order_form}/share-links/{link['id']}"
        assert w.call(None, "DELETE", url).status_code == 401
        assert w.call(w.cara, "DELETE", url).status_code == 404
        assert self.link_row(w, link["id"])["status"] == "active"

    def test_says_so_for_a_link_that_is_not_there_or_an_id_that_is_not_an_id(self, w):
        assert w.call(w.admin, "DELETE", f"/admin/diagrams/{w.order_form}/share-links/{ZERO}").status_code == 404
        assert w.call(w.admin, "DELETE", f"/admin/diagrams/{w.order_form}/share-links/nope").status_code == 400

    def test_shows_in_the_diagram_list_as_one_link_fewer(self, w):
        def active() -> int:
            return next(d for d in w.list()["items"] if d["id"] == w.order_form)["activeLinks"]

        before = active()
        link = w.share(w.cara, w.order_form)
        assert active() == before + 1
        w.call(w.admin, "DELETE", f"/admin/diagrams/{w.order_form}/share-links/{link['id']}")
        assert active() == before
