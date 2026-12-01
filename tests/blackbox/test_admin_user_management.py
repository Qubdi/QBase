"""Port of node-reference:server/test/admin-user-management.test.ts, the first `describe` (34 of 38 cases); the two-admin cases are in
tests/blackbox/test_admin_two_admins.py. Black-box.

Node's `ctx.db` reads and writes become SQL over psycopg; `createSession(db, id, 7)` (a session with no browser) is a
login with an empty User-Agent, which the server stores as null. The describe blocks ran in order over one app and
shared accounts by email; one app for the file here too (module_session). `it.each` rows are parametrize rows.
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timedelta, timezone

import psycopg
import pytest

from helpers import Session, TestUser

CHROME = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/126.0.0.0 Safari/537.36"
)
PASSWORD = "Password-123!"
NIL = "00000000-0000-4000-8000-000000000000"


class W:
    s: Session
    admin: TestUser
    conn: psycopg.Connection


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    x = W()
    x.s = module_session
    x.admin = module_session.register_user("admin@example.com")
    with psycopg.connect(database_url, autocommit=True) as conn:
        x.conn = conn
        yield x


def call(w: W, who: TestUser | None, method: str, url: str, payload=None):
    kw = {"json": payload} if payload is not None else {}
    return w.s.client.request(method, url, headers=who.headers if who else {}, **kw)


def person(w: W, email: str, user_agent: str | None = CHROME) -> TestUser:
    """A new account, signed in from a browser that says what it is (None: one that says nothing)."""
    made = w.s.register_user(email)
    res = w.s.client.post(
        "/auth/login", headers={"user-agent": user_agent or ""}, json={"email": email, "password": PASSWORD}
    )
    assert res.status_code == 200
    return TestUser(id=made.id, email=email, cookie=f"qbase_session={res.cookies.get('qbase_session')}")


def listed(w: W, user_id: str) -> dict:
    res = call(w, w.admin, "GET", "/admin/users?limit=100")
    assert res.status_code == 200
    return next(u for u in res.json()["items"] if u["id"] == user_id)


def signed_in(w: W, who: TestUser) -> bool:
    return call(w, who, "GET", "/auth/me").status_code == 200


def rows_for(w: W, action: str) -> list[dict]:
    cur = w.conn.execute("select id, user_id, meta from audit_log where action = %s order by id", (action,))
    return [{"id": i, "userId": str(u), "meta": m} for i, u, m in cur.fetchall()]


def count(w: W, sql: str, params: tuple) -> int:
    return w.conn.execute(sql, params).fetchone()[0]


def seconds_since(iso: str) -> float:
    return time.time() - datetime.fromisoformat(iso).timestamp()


class TestLastSignInAndWhoIsSignedIn:
    def test_has_neither_for_an_account_nobody_has_signed_in_to(self, w):
        made = w.s.register_user("never@example.com")
        # register_user signs in; end that session to get a fresh account
        call(w, w.admin, "DELETE", f"/admin/users/{made.id}/sessions")
        w.conn.execute("update users set last_login_at = null where id = %s", (made.id,))
        row = listed(w, made.id)
        assert row["lastLoginAt"] is None
        assert row["lastActiveAt"] is None

    def test_shows_when_they_signed_in_and_that_they_are_signed_in_now(self, w):
        anna = person(w, "anna@example.com")
        row = listed(w, anna.id)
        assert seconds_since(row["lastLoginAt"]) < 60
        assert seconds_since(row["lastActiveAt"]) < 60

    def test_reports_the_sessions_last_use_as_their_last_activity(self, w):
        bob = person(w, "bob@example.com")
        when = (datetime.now(timezone.utc) - timedelta(hours=3)).replace(microsecond=0)
        w.conn.execute("update sessions set last_seen_at = %s where user_id = %s", (when, bob.id))
        got = datetime.fromisoformat(listed(w, bob.id)["lastActiveAt"])
        assert got == when

    def test_keeps_the_last_sign_in_but_is_no_longer_signed_in_once_the_session_expires(self, w):
        cara = person(w, "cara@example.com")
        w.conn.execute(
            "update sessions set expires_at = %s where user_id = %s",
            (datetime.now(timezone.utc) - timedelta(seconds=60), cara.id),
        )
        row = listed(w, cara.id)
        assert row["lastLoginAt"] is not None
        assert row["lastActiveAt"] is None

    def test_says_so_for_every_user_on_a_page_from_one_lookup_of_the_page(self, w):
        res = call(w, w.admin, "GET", "/admin/users?limit=100")
        items = res.json()["items"]
        assert len(items) > 3
        for u in items:
            assert "lastLoginAt" in u
            assert "lastActiveAt" in u


class TestGetUserSessions:
    def test_lists_the_live_session_with_when_and_from_which_browser_and_nothing_secret(self, w):
        dave = person(w, "dave@example.com")
        res = call(w, w.admin, "GET", f"/admin/users/{dave.id}/sessions")
        assert res.status_code == 200
        listing = res.json()
        assert len(listing) == 1
        assert sorted(listing[0].keys()) == ["createdAt", "expiresAt", "lastSeenAt", "userAgent"]
        assert listing[0]["userAgent"] == CHROME
        # not the hash that stands for the cookie, nor anything like it
        assert dave.cookie.split("=")[1] not in res.text
        (row_id,) = w.conn.execute("select id from sessions where user_id = %s", (dave.id,)).fetchone()
        assert row_id not in res.text

    def test_has_a_null_browser_for_a_session_that_did_not_say(self, w):
        eve = person(w, "eve@example.com", None)
        session = call(w, w.admin, "GET", f"/admin/users/{eve.id}/sessions").json()[0]
        assert session["userAgent"] is None

    def test_leaves_out_a_session_that_has_expired(self, w):
        finn = person(w, "finn@example.com")
        w.conn.execute(
            "update sessions set expires_at = %s where user_id = %s",
            (datetime.now(timezone.utc) - timedelta(seconds=1), finn.id),
        )
        assert call(w, w.admin, "GET", f"/admin/users/{finn.id}/sessions").json() == []

    def test_is_an_empty_list_for_an_account_that_is_not_signed_in(self, w):
        made = person(w, "quiet@example.com", None)
        w.conn.execute("delete from sessions where user_id = %s", (made.id,))
        assert call(w, w.admin, "GET", f"/admin/users/{made.id}/sessions").json() == []

    def test_is_for_admins_only_and_for_accounts_that_exist(self, w):
        gus = person(w, "gus@example.com")
        assert call(w, None, "GET", f"/admin/users/{gus.id}/sessions").status_code == 401
        assert call(w, gus, "GET", f"/admin/users/{gus.id}/sessions").status_code == 404
        assert call(w, w.admin, "GET", f"/admin/users/{NIL}/sessions").status_code == 404
        assert call(w, w.admin, "GET", "/admin/users/nope/sessions").status_code == 400


class TestDeleteUserSessions:
    def test_ends_the_session_at_once_and_records_who_did_it_to_whom(self, w):
        hana = person(w, "hana@example.com")
        assert signed_in(w, hana) is True

        res = call(w, w.admin, "DELETE", f"/admin/users/{hana.id}/sessions")

        assert res.status_code == 200
        assert res.json() == {"signedOut": 1}
        assert signed_in(w, hana) is False
        assert listed(w, hana.id)["lastActiveAt"] is None
        rows = [r for r in rows_for(w, "user.sign_out") if (r["meta"] or {}).get("targetUserId") == hana.id]
        assert len(rows) == 1
        assert rows[0]["userId"] == w.admin.id
        assert rows[0]["meta"] == {"targetUserId": hana.id}

    def test_can_be_signed_in_to_again_afterwards(self, w):
        ivan = person(w, "ivan@example.com")
        call(w, w.admin, "DELETE", f"/admin/users/{ivan.id}/sessions")
        again = w.s.client.post("/auth/login", json={"email": "ivan@example.com", "password": PASSWORD})
        assert again.status_code == 200

    def test_says_nothing_was_done_and_writes_no_row_when_they_were_not_signed_in(self, w):
        jo = person(w, "jo@example.com")
        call(w, w.admin, "DELETE", f"/admin/users/{jo.id}/sessions")
        before = len(rows_for(w, "user.sign_out"))

        res = call(w, w.admin, "DELETE", f"/admin/users/{jo.id}/sessions")

        assert res.status_code == 200
        assert res.json() == {"signedOut": 0}
        assert len(rows_for(w, "user.sign_out")) == before

    def test_does_not_count_a_session_that_had_already_expired(self, w):
        kim = person(w, "kim@example.com")
        w.conn.execute(
            "update sessions set expires_at = %s where user_id = %s",
            (datetime.now(timezone.utc) - timedelta(seconds=1), kim.id),
        )
        before = len(rows_for(w, "user.sign_out"))
        res = call(w, w.admin, "DELETE", f"/admin/users/{kim.id}/sessions")
        assert res.json() == {"signedOut": 0}
        assert len(rows_for(w, "user.sign_out")) == before

    def test_lets_go_of_the_diagrams_they_were_editing(self, w):
        lena = person(w, "lena@example.com")
        w.s.grant(lena, "editor")
        diagram_id = w.s.create_diagram(lena, "Lena diagram")
        locked = call(w, lena, "POST", f"/diagrams/{diagram_id}/lock", {"editorId": "tab-1"})
        assert locked.status_code == 200
        assert count(w, "select count(*) from diagram_locks where diagram_id = %s", (diagram_id,)) == 1

        call(w, w.admin, "DELETE", f"/admin/users/{lena.id}/sessions")

        assert count(w, "select count(*) from diagram_locks where diagram_id = %s", (diagram_id,)) == 0

    def test_leaves_everyone_else_signed_in(self, w):
        max_ = person(w, "max@example.com")
        nina = person(w, "nina@example.com")
        call(w, w.admin, "DELETE", f"/admin/users/{max_.id}/sessions")
        assert signed_in(w, nina) is True
        assert signed_in(w, w.admin) is True

    def test_refuses_to_sign_the_caller_out_of_their_own_session(self, w):
        res = call(w, w.admin, "DELETE", f"/admin/users/{w.admin.id}/sessions")
        assert res.status_code == 400
        assert res.json()["error"] == "cannot_sign_out_self"
        assert signed_in(w, w.admin) is True

    def test_is_for_admins_only_and_for_accounts_that_exist(self, w):
        omar = person(w, "omar@example.com")
        pia = person(w, "pia@example.com")
        assert call(w, None, "DELETE", f"/admin/users/{pia.id}/sessions").status_code == 401
        assert call(w, omar, "DELETE", f"/admin/users/{pia.id}/sessions").status_code == 404
        assert signed_in(w, pia) is True
        assert call(w, w.admin, "DELETE", f"/admin/users/{NIL}/sessions").status_code == 404


def bulk(w: W, who: TestUser | None, action: str, ids: list[str]):
    return call(w, who, "POST", "/admin/users/bulk", {"action": action, "ids": ids})


def flags(w: W, ids: list[str]) -> dict[str, bool]:
    cur = w.conn.execute("select id, is_active from users where id = any(%s::uuid[])", (ids,))
    return {str(i): a for i, a in cur.fetchall()}


def targets_of(w: W, action: str, ids: list[str]) -> list[dict]:
    return [r for r in rows_for(w, action) if (r["meta"] or {}).get("targetUserId", "") in ids]


class TestBulkDisable:
    def test_turns_off_every_account_ends_their_sessions_and_records_each_one(self, w):
        a, b, c = (person(w, f"d{i}@example.com") for i in (1, 2, 3))

        res = bulk(w, w.admin, "disable", [a.id, b.id, c.id])

        assert res.status_code == 200
        assert res.json() == {"changed": 3, "unchanged": 0}
        assert flags(w, [a.id, b.id, c.id]) == {a.id: False, b.id: False, c.id: False}
        for who in (a, b, c):
            assert signed_in(w, who) is False
            assert count(w, "select count(*) from sessions where user_id = %s", (who.id,)) == 0
        rows = targets_of(w, "user.disable", [a.id, b.id, c.id])
        assert sorted(r["meta"]["targetUserId"] for r in rows) == sorted([a.id, b.id, c.id])
        assert all(r["userId"] == w.admin.id for r in rows)
        # ids only: never an address
        assert "@" not in json.dumps([r["meta"] for r in rows])

    def test_lets_go_of_the_diagrams_they_were_editing(self, w):
        a = person(w, "dl@example.com")
        w.s.grant(a, "editor")
        diagram_id = w.s.create_diagram(a, "Locked by dl")
        call(w, a, "POST", f"/diagrams/{diagram_id}/lock", {"editorId": "tab"})

        bulk(w, w.admin, "disable", [a.id])

        assert count(w, "select count(*) from diagram_locks where diagram_id = %s", (diagram_id,)) == 0

    def test_counts_an_account_that_is_already_disabled_as_unchanged_with_no_row(self, w):
        a = person(w, "d4@example.com")
        b = person(w, "d5@example.com")
        bulk(w, w.admin, "disable", [a.id])
        before = len(targets_of(w, "user.disable", [a.id, b.id]))

        res = bulk(w, w.admin, "disable", [a.id, b.id])

        assert res.json() == {"changed": 1, "unchanged": 1}
        assert len(targets_of(w, "user.disable", [a.id, b.id])) == before + 1


class TestBulkEnable:
    def test_turns_accounts_back_on_and_says_what_it_did_not_need_to(self, w):
        a = person(w, "e1@example.com")
        b = person(w, "e2@example.com")
        already_on = person(w, "e3@example.com")
        bulk(w, w.admin, "disable", [a.id, b.id])

        res = bulk(w, w.admin, "enable", [a.id, b.id, already_on.id])

        assert res.json() == {"changed": 2, "unchanged": 1}
        assert flags(w, [a.id, b.id, already_on.id]) == {a.id: True, b.id: True, already_on.id: True}
        rows = targets_of(w, "user.enable", [a.id, b.id, already_on.id])
        assert sorted(r["meta"]["targetUserId"] for r in rows) == sorted([a.id, b.id])
        # and they can sign in again
        login = w.s.client.post("/auth/login", json={"email": "e1@example.com", "password": PASSWORD})
        assert login.status_code == 200

    def test_may_include_the_caller_it_changes_nothing_for_them(self, w):
        a = person(w, "e4@example.com")
        bulk(w, w.admin, "disable", [a.id])
        res = bulk(w, w.admin, "enable", [w.admin.id, a.id])
        assert res.status_code == 200
        assert res.json() == {"changed": 1, "unchanged": 1}


class TestBulkDelete:
    def test_removes_the_accounts_keeps_their_diagrams_with_the_admin_and_records_each(self, w):
        a = person(w, "x1@example.com")
        b = person(w, "x2@example.com")
        w.s.grant(a, "editor")
        kept = w.s.create_diagram(a, "Survives its author")

        res = bulk(w, w.admin, "delete", [a.id, b.id])

        assert res.json() == {"changed": 2, "unchanged": 0}
        assert count(w, "select count(*) from users where id = any(%s::uuid[])", ([a.id, b.id],)) == 0
        (owner,) = w.conn.execute("select owner_id from diagrams where id = %s", (kept,)).fetchone()
        assert str(owner) == w.admin.id
        assert signed_in(w, a) is False
        rows = targets_of(w, "user.delete", [a.id, b.id])
        assert len(rows) == 2
        assert all(r["userId"] == w.admin.id for r in rows)

    def test_may_delete_an_admin_while_another_can_still_sign_in(self, w):
        other = person(w, "x3@example.com")
        call(w, w.admin, "PATCH", f"/admin/users/{other.id}", {"isAdmin": True, "adminPassword": PASSWORD})
        res = bulk(w, w.admin, "delete", [other.id])
        assert res.status_code == 200
        assert res.json()["changed"] == 1

    def test_may_delete_an_admin_who_is_already_disabled(self, w):
        other = person(w, "x4@example.com")
        call(w, w.admin, "PATCH", f"/admin/users/{other.id}", {"isAdmin": True, "adminPassword": PASSWORD})
        call(w, w.admin, "PATCH", f"/admin/users/{other.id}", {"isActive": False})
        assert bulk(w, w.admin, "delete", [other.id]).status_code == 200


class TestWhatItWillNotDo:
    @pytest.mark.parametrize(
        "action,error", [("disable", "cannot_disable_self"), ("delete", "cannot_delete_self")]
    )
    def test_refuses_to_act_on_the_caller_and_changes_nothing_at_all(self, w, action, error):
        a = person(w, f"self-{action}@example.com")
        before = len(rows_for(w, f"user.{action}"))

        res = bulk(w, w.admin, action, [a.id, w.admin.id])

        assert res.status_code == 400
        assert res.json()["error"] == error
        assert flags(w, [a.id])[a.id] is True
        assert signed_in(w, a) is True
        assert signed_in(w, w.admin) is True
        assert len(rows_for(w, f"user.{action}")) == before

    def test_refuses_to_set_the_callers_own_password_and_points_to_change_password(self, w):
        res = call(w, w.admin, "PATCH", f"/admin/users/{w.admin.id}", {"password": "Another-Password-9!"})
        assert res.status_code == 400
        assert res.json()["error"] == "use_change_password"
        assert signed_in(w, w.admin) is True

    def test_counts_a_repeated_id_once(self, w):
        a = person(w, "dup@example.com")
        res = bulk(w, w.admin, "disable", [a.id, a.id, a.id])
        assert res.json() == {"changed": 1, "unchanged": 0}
        assert len(targets_of(w, "user.disable", [a.id])) == 1

    def test_counts_an_id_that_matches_no_account_as_unchanged(self, w):
        a = person(w, "real@example.com")
        res = bulk(w, w.admin, "disable", [a.id, NIL])
        assert res.json() == {"changed": 1, "unchanged": 1}
        none = bulk(w, w.admin, "delete", [NIL])
        assert none.json() == {"changed": 0, "unchanged": 1}

    def test_refuses_a_request_that_is_not_shaped_right(self, w):
        a = person(w, "shape@example.com")
        for body in [
            {},
            {"action": "disable"},
            {"ids": [a.id]},
            {"action": "promote", "ids": [a.id]},
            {"action": "disable", "ids": []},
            {"action": "disable", "ids": ["nope"]},
            {"action": "disable", "ids": [a.id] * 101},
            {"action": "disable", "ids": a.id},
        ]:
            res = call(w, w.admin, "POST", "/admin/users/bulk", body)
            assert res.status_code == 400, json.dumps(body)
        assert flags(w, [a.id])[a.id] is True

    def test_takes_a_hundred_ids_at_most_and_exactly_a_hundred_is_fine(self, w):
        ids = [f"00000000-0000-4000-8000-{i:012d}" for i in range(100)]
        res = bulk(w, w.admin, "delete", ids)
        assert res.status_code == 200
        assert res.json() == {"changed": 0, "unchanged": 100}

    def test_is_for_admins_only(self, w):
        member = person(w, "member@example.com")
        a = person(w, "victim@example.com")
        assert bulk(w, None, "disable", [a.id]).status_code == 401
        assert bulk(w, member, "disable", [a.id]).status_code == 404
        assert flags(w, [a.id])[a.id] is True
