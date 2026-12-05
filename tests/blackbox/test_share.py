"""Port of node-reference:server/test/share.test.ts (34 cases). Black-box.

Node's `ctx.db` reads and writes are SQL over psycopg; the constants it imported are literals copied from
node-reference:server/src/share/routes.ts: MAX_LISTED_LINKS = 200, MAX_ACTIVE_LINKS = 100, and the create lock key
`share-links:<diagramId>` (taken with pg_advisory_lock(hashtextextended(key, 0)), as the route does with its
transaction-level variant). Node's Promise.all / setTimeout races are threads and sleeps.
Every case starts from its own people and diagram on an emptied database; the rate
limit groups each need their own settings (SHARE_RATE_LIMIT, TRUST_PROXY), as Node built a new app for each case.
"""

from __future__ import annotations

import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser, wait_for_lock_waiter

MAX_LISTED_LINKS = 200
MAX_ACTIVE_LINKS = 100


def lock_key(diagram_id: str) -> str:
    return f"share-links:{diagram_id}"


def iso(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


class W:
    s: Session
    owner: TestUser
    editor: TestUser
    viewer: TestUser
    stranger: TestUser
    id: str

    def create_link(self, user: TestUser | None, payload: dict | None = None, diagram_id: str | None = None):
        headers = user.headers if user else {}
        return self.s.client.post(f"/diagrams/{diagram_id or self.id}/share-links", headers=headers, json=payload or {})

    def open(self, token: str, headers: dict | None = None):
        return self.s.client.get(f"/s/{token}", headers=headers or {})

    def publish(self):
        return self.s.client.post(f"/diagrams/{self.id}/publish", headers=self.owner.headers, json={})

    def sql(self, query: str, params: tuple = ()):
        return self.conn.execute(query, params)

    def insert_links(self, diagram_id: str, rows: list[tuple]):
        """rows of (token_hash, created_at | None, revoked_at | None)"""
        with self.conn.cursor() as cur:
            cur.executemany(
                "insert into share_links (diagram_id, token_hash, created_at, revoked_at) "
                "values (%s, %s, coalesce(%s, now()), %s)",
                [(diagram_id, *r) for r in rows],
            )


@pytest.fixture
def w(session: Session, database_url: str):
    """People, a diagram and a connection for each test, on an emptied database: no test relies on another's links."""
    w = W()
    s = w.s = session
    w.url = database_url
    w.owner = s.register_user("owner@example.com")
    w.editor = s.register_user("editor@example.com")
    w.viewer = s.register_user("viewer@example.com")
    w.stranger = s.register_user("stranger@example.com")
    w.id = s.create_diagram(w.owner)
    s.grant(w.editor, "editor")
    s.grant(w.viewer, "viewer")
    w.conn = psycopg.connect(database_url, autocommit=True)
    yield w
    w.conn.close()


class TestManagement:
    def test_requires_login(self, w):
        assert w.create_link(None).status_code == 401

    def test_lets_owners_and_editors_create_links_but_not_viewers_or_strangers(self, w):
        assert w.create_link(w.owner).status_code == 201
        assert w.create_link(w.editor).status_code == 201
        assert w.create_link(w.viewer).status_code == 403
        assert w.create_link(w.stranger).status_code == 404

    def test_returns_the_raw_token_once_and_stores_only_its_hash(self, w):
        res = w.create_link(w.owner, {"access": "anyone"})
        body = res.json()
        assert re.fullmatch(r"[A-Za-z0-9_-]{22}", body["token"])
        assert "tokenHash" not in body
        (token_hash,) = w.sql("select token_hash from share_links where id = %s", (body["id"],)).fetchone()
        assert token_hash != body["token"]
        assert re.fullmatch(r"[0-9a-f]{64}", token_hash)

        listing = w.s.client.get(f"/diagrams/{w.id}/share-links", headers=w.owner.headers)
        assert body["token"] not in listing.text
        assert token_hash not in listing.text

    def test_caps_the_list_at_the_newest_links(self, w):
        crowded = w.s.create_diagram(w.owner, "Crowded")
        w.insert_links(crowded, [(f"crowded-{n}", None, None) for n in range(MAX_LISTED_LINKS + 5)])
        listing = w.s.client.get(f"/diagrams/{crowded}/share-links", headers=w.owner.headers)
        assert len(listing.json()) == MAX_LISTED_LINKS

    def test_keeps_working_links_on_the_list_when_many_revoked_ones_are_newer(self, w):
        churned = w.s.create_diagram(w.owner, "Churned")
        old = datetime.now(UTC) - timedelta(hours=24)
        now = datetime.now(UTC)
        w.insert_links(
            churned,
            [("churned-old-1", old, None), ("churned-old-2", old, None)]
            + [(f"churned-revoked-{n}", None, now) for n in range(MAX_LISTED_LINKS + 5)],
        )
        listing = w.s.client.get(f"/diagrams/{churned}/share-links", headers=w.owner.headers).json()
        assert len(listing) == MAX_LISTED_LINKS
        assert len([item for item in listing if item["revokedAt"] is None]) == 2
        # and the working ones head the list
        assert listing[0]["revokedAt"] is None
        assert listing[1]["revokedAt"] is None

    def test_makes_creates_for_one_diagram_wait_for_each_other_so_the_cap_holds(self, w):
        racing = w.s.create_diagram(w.owner, "Racing")
        w.insert_links(racing, [(f"racing-{n}", None, None) for n in range(MAX_ACTIVE_LINKS - 1)])
        # another create is in the middle of its count and insert
        with psycopg.connect(w.url, autocommit=True) as other:
            other.execute("select pg_advisory_lock(hashtextextended(%s, 0))", (lock_key(racing),))
            result: dict = {}

            def create():
                result["res"] = w.create_link(w.owner, {}, racing)

            t = threading.Thread(target=create)
            t.start()
            wait_for_lock_waiter(w.url)
            assert "res" not in result
            # it carries on once the other is done, and counts what that left
            other.execute("select pg_advisory_unlock(hashtextextended(%s, 0))", (lock_key(racing),))
            t.join(30)
            assert result["res"].status_code == 201
        assert w.create_link(w.owner, {}, racing).status_code == 409

    def test_lets_only_one_of_several_simultaneous_creates_take_the_last_place(self, w):
        racing = w.s.create_diagram(w.owner, "Racing together")
        w.insert_links(racing, [(f"together-{n}", None, None) for n in range(MAX_ACTIVE_LINKS - 1)])
        with ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _i: w.create_link(w.owner, {}, racing), range(8)))
        assert sorted(r.status_code for r in results) == [201, 409, 409, 409, 409, 409, 409, 409]

    def test_stops_at_the_cap_of_open_links_per_diagram_and_revoking_makes_room(self, w):
        busy = w.s.create_diagram(w.owner, "Busy")
        w.insert_links(busy, [(f"busy-{n}", None, None) for n in range(MAX_ACTIVE_LINKS)])
        refused = w.create_link(w.owner, {}, busy)
        assert refused.status_code == 409
        assert refused.json()["error"] == "too_many_links"
        # links nobody can open do not count against the cap
        w.sql("update share_links set revoked_at = now() where token_hash = 'busy-0'")
        assert w.create_link(w.owner, {}, busy).status_code == 201
        assert w.create_link(w.owner, {}, busy).status_code == 409

    def test_hides_the_list_from_viewers_and_strangers(self, w):
        assert w.s.client.get(f"/diagrams/{w.id}/share-links", headers=w.viewer.headers).status_code == 403
        assert w.s.client.get(f"/diagrams/{w.id}/share-links", headers=w.stranger.headers).status_code == 404

    def test_validates_input(self, w):
        assert w.create_link(w.owner, {"access": "everyone"}).status_code == 400
        assert w.create_link(w.owner, {"expiresAt": "2001-01-01T00:00:00Z"}).status_code == 400
        assert w.create_link(w.owner, {"expiresAt": "tomorrow"}).status_code == 400

    def test_changes_access_expiry_and_live_and_clears_expiry_with_null(self, w):
        link_id = w.create_link(w.owner).json()["id"]
        soon = iso(datetime.now(UTC) + timedelta(hours=1))

        def patch(payload):
            return w.s.client.patch(f"/diagrams/{w.id}/share-links/{link_id}", headers=w.editor.headers, json=payload)

        a = patch({"access": "signed_in", "expiresAt": soon, "live": True})
        assert a.json()["access"] == "signed_in"
        assert a.json()["live"] is True
        assert iso(datetime.fromisoformat(a.json()["expiresAt"].replace("Z", "+00:00"))) == soon
        b = patch({"expiresAt": None})
        assert b.json()["expiresAt"] is None
        assert b.json()["access"] == "signed_in"
        assert patch({}).status_code == 400

    def test_stops_viewers_from_changing_or_revoking_links(self, w):
        link_id = w.create_link(w.owner).json()["id"]
        p = w.s.client.patch(
            f"/diagrams/{w.id}/share-links/{link_id}", headers=w.viewer.headers, json={"access": "off"}
        )
        assert p.status_code == 403
        d = w.s.client.delete(f"/diagrams/{w.id}/share-links/{link_id}", headers=w.viewer.headers)
        assert d.status_code == 403

    def test_does_not_let_a_link_be_managed_through_a_different_diagram(self, w):
        other = w.s.create_diagram(w.owner, "Other")
        link_id = w.create_link(w.owner).json()["id"]
        res = w.s.client.delete(f"/diagrams/{other}/share-links/{link_id}", headers=w.owner.headers)
        assert res.status_code == 404

    def test_audits_create_update_revoke_and_regenerate(self, w):
        fresh = w.s.create_diagram(w.owner, "Audited")
        made = w.create_link(w.owner, {}, fresh).json()
        w.s.client.patch(f"/diagrams/{fresh}/share-links/{made['id']}", headers=w.owner.headers, json={"live": True})
        w.s.client.post(f"/diagrams/{fresh}/share-links/{made['id']}/regenerate", headers=w.owner.headers)
        w.s.client.delete(f"/diagrams/{fresh}/share-links/{made['id']}", headers=w.owner.headers)
        actions = [
            r[0]
            for r in w.sql(
                "select action from audit_log where diagram_id = %s and action like 'share.%%' order by at, id",
                (fresh,),
            ).fetchall()
        ]
        assert actions == ["share.create", "share.update", "share.regenerate", "share.revoke"]

    def test_audits_a_revoke_once_when_two_requests_revoke_at_the_same_time(self, w):
        fresh = w.s.create_diagram(w.owner, "Double revoke")
        made = w.create_link(w.owner, {}, fresh).json()

        def revoke(_i):
            return w.s.client.delete(f"/diagrams/{fresh}/share-links/{made['id']}", headers=w.owner.headers)

        with ThreadPoolExecutor(3) as pool:
            results = list(pool.map(revoke, range(3)))
        assert [r.status_code for r in results] == [204, 204, 204]
        (n,) = w.sql(
            "select count(*) from audit_log where diagram_id = %s and action = 'share.revoke'", (fresh,)
        ).fetchone()
        assert n == 1


class TestPublicRoute:
    def test_404s_while_nothing_is_published(self, w):
        fresh = w.s.create_diagram(w.owner, "Unpublished")
        token = w.create_link(w.owner, {}, fresh).json()["token"]
        assert w.open(token).status_code == 404

    def test_serves_the_latest_snapshot_and_never_the_working_copy(self, w):
        token = w.create_link(w.owner).json()["token"]
        w.publish()
        w.s.client.put(
            f"/diagrams/{w.id}",
            headers=w.owner.headers,
            json=w.s.with_base(
                w.owner, w.id, {"title": "Draft title", "content": {**SAMPLE_CONTENT, "name": "Draft"}}
            ),
        )
        res = w.open(token)
        assert res.status_code == 200
        body = res.json()
        assert body["title"] == "My diagram"
        assert body["version"] == 1
        assert body["content"] == SAMPLE_CONTENT
        assert "Draft" not in res.text
        assert w.owner.id not in res.text
        assert "owner@example.com" not in res.text

        w.publish()
        after = w.open(token).json()
        assert after["version"] == 2
        assert after["title"] == "Draft title"

    def test_works_without_any_session_cookie(self, w):
        w.publish()  # a link shows the published copy
        token = w.create_link(w.owner).json()["token"]
        assert w.s.client.get(f"/s/{token}").status_code == 200

    def test_404s_for_unknown_and_malformed_tokens(self, w):
        assert w.open("A" * 22).status_code == 404
        assert w.open("nope").status_code == 404
        assert w.open("x" * 300).status_code == 404

    def test_404s_once_the_link_is_revoked_and_revoking_twice_is_harmless(self, w):
        w.publish()  # a link shows the published copy
        made = w.create_link(w.owner).json()
        assert w.open(made["token"]).status_code == 200

        def delete():
            return w.s.client.delete(f"/diagrams/{w.id}/share-links/{made['id']}", headers=w.owner.headers)

        assert delete().status_code == 204
        assert delete().status_code == 204
        assert w.open(made["token"]).status_code == 404

    def test_404s_once_the_link_has_expired(self, w):
        w.publish()  # a link shows the published copy
        made = w.create_link(w.owner, {"expiresAt": iso(datetime.now(UTC) + timedelta(hours=1))}).json()
        assert w.open(made["token"]).status_code == 200
        w.sql("update share_links set expires_at = now() - interval '1 second' where id = %s", (made["id"],))
        assert w.open(made["token"]).status_code == 404

    def test_404s_when_access_is_off_and_comes_back_when_re_enabled(self, w):
        w.publish()  # a link shows the published copy
        made = w.create_link(w.owner).json()

        def patch(access):
            return w.s.client.patch(
                f"/diagrams/{w.id}/share-links/{made['id']}", headers=w.owner.headers, json={"access": access}
            )

        patch("off")
        assert w.open(made["token"]).status_code == 404
        patch("anyone")
        assert w.open(made["token"]).status_code == 200

    def test_asks_anonymous_visitors_to_sign_in_for_signed_in_links(self, w):
        w.publish()  # a link shows the published copy
        token = w.create_link(w.owner, {"access": "signed_in"}).json()["token"]
        anon = w.open(token)
        assert anon.status_code == 401
        assert anon.json()["error"] == "login_required"
        assert w.open(token, w.stranger.headers).status_code == 200

    def test_tells_caches_not_to_keep_what_a_link_shows_found_or_not(self, w):
        w.publish()
        made = w.create_link(w.owner).json()
        ok = w.open(made["token"])
        assert ok.status_code == 200
        assert ok.headers["cache-control"] == "no-store"
        missing = w.open("x" * 43)
        assert missing.status_code == 404
        assert missing.headers["cache-control"] == "no-store"

    def test_invalidates_the_old_token_on_regenerate(self, w):
        w.publish()  # a link shows the published copy
        made = w.create_link(w.owner).json()
        re_ = w.s.client.post(f"/diagrams/{w.id}/share-links/{made['id']}/regenerate", headers=w.owner.headers)
        assert re_.status_code == 200
        assert re_.json()["token"] != made["token"]
        assert w.open(made["token"]).status_code == 404
        assert w.open(re_.json()["token"]).status_code == 200

    def test_refuses_to_regenerate_a_link_that_is_revoked_while_the_request_is_running(self, w):
        made = w.create_link(w.owner).json()
        result: dict = {}
        # an open transaction revokes the link, uncommitted: the route still reads it as live, and its update waits
        # on the row lock
        with psycopg.connect(w.url) as tx:
            tx.execute("update share_links set revoked_at = now() where id = %s", (made["id"],))

            def regenerate():
                result["res"] = w.s.client.post(
                    f"/diagrams/{w.id}/share-links/{made['id']}/regenerate", headers=w.owner.headers
                )

            t = threading.Thread(target=regenerate)
            t.start()
            wait_for_lock_waiter(w.url)
            tx.commit()
            t.join(30)
        res = result["res"]
        assert res.status_code == 409
        assert res.json()["error"] == "revoked"
        # the revoked link's token was not replaced
        (revoked_at,) = w.sql("select revoked_at from share_links where id = %s", (made["id"],)).fetchone()
        assert revoked_at is not None
        assert w.open(made["token"]).status_code == 404

    def test_refuses_to_regenerate_a_revoked_link(self, w):
        made = w.create_link(w.owner).json()
        w.s.client.delete(f"/diagrams/{w.id}/share-links/{made['id']}", headers=w.owner.headers)
        re_ = w.s.client.post(f"/diagrams/{w.id}/share-links/{made['id']}/regenerate", headers=w.owner.headers)
        assert re_.status_code == 409

    def test_exposes_no_way_to_modify_anything(self, w):
        token = w.create_link(w.owner).json()["token"]
        for method in ["POST", "PUT", "PATCH", "DELETE"]:
            res = w.s.client.request(method, f"/s/{token}", json={"title": "hacked"})
            assert res.status_code == 404, method
        check = w.s.client.get(f"/diagrams/{w.id}", headers=w.owner.headers)
        assert check.json()["title"] != "hacked"

    def test_stops_serving_after_the_diagram_is_deleted(self, w):
        tmp = w.s.create_diagram(w.owner, "Temp")
        token = w.create_link(w.owner, {}, tmp).json()["token"]
        w.s.client.post(f"/diagrams/{tmp}/publish", headers=w.owner.headers, json={})
        assert w.open(token).status_code == 200
        w.s.client.delete(f"/diagrams/{tmp}", headers=w.owner.headers)
        assert w.open(token).status_code == 404


class TestShareRateLimit:
    @pytest.mark.config(SHARE_RATE_LIMIT="3")
    def test_answers_429_after_too_many_public_requests(self, session: Session):
        statuses = [session.client.get(f"/s/{'A' * 22}").status_code for _ in range(5)]
        assert statuses[:3] == [404, 404, 404]
        assert statuses[3:] == [429, 429]

    @pytest.mark.config(SHARE_RATE_LIMIT="1")
    def test_does_not_rate_limit_the_authenticated_api(self, session: Session):
        user = session.register_user("limit-check@example.com")
        for _ in range(4):
            assert session.client.get("/auth/me", headers=user.headers).status_code == 200


def hit(session: Session, forwarded_for: str) -> int:
    return session.client.get(f"/s/{'A' * 22}", headers={"x-forwarded-for": forwarded_for}).status_code


class TestShareRateLimitBehindAProxy:
    @pytest.mark.config(SHARE_RATE_LIMIT="2")
    def test_keys_on_the_proxy_address_when_no_proxy_is_trusted(self, session: Session):
        assert hit(session, "1.1.1.1") == 404
        assert hit(session, "2.2.2.2") == 404
        # different visitors, one bucket
        assert hit(session, "3.3.3.3") == 429

    @pytest.mark.config(SHARE_RATE_LIMIT="1", TRUST_PROXY="1")
    def test_trusts_a_number_of_proxy_hops(self, session: Session):
        assert hit(session, "1.1.1.1") == 404
        assert hit(session, "2.2.2.2") == 404
        assert hit(session, "1.1.1.1") == 429

    # Node passed trustProxy: true as a config override; the real config refuses TRUST_PROXY=true at start (any visitor
    # can send X-Forwarded-For), so the trusted proxy is named by address: the harness connects from 127.0.0.1
    @pytest.mark.config(SHARE_RATE_LIMIT="1", TRUST_PROXY="127.0.0.1")
    def test_keys_on_the_visitor_address_when_the_proxy_is_trusted(self, session: Session):
        assert hit(session, "1.1.1.1") == 404
        assert hit(session, "2.2.2.2") == 404
        assert hit(session, "1.1.1.1") == 429
