"""Port of node-reference:server/test/sign-in-tracking.test.ts (15 cases), black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. One app for the file
(beforeAll -> `module_session`, with the admin signed in once).

Node imported createSession / getSessionUser and two constants from src/auth/sessions.ts; here everything goes over
HTTP plus SQL through the `db` fixture:
  LAST_SEEN_SECONDS = 5 * 60 (sessions.ts: a session's last_seen_at is rewritten at most this often)
  MAX_USER_AGENT_LENGTH = 200 (sessions.ts: the User-Agent kept per session)
Replaced cases: "is empty when the browser sent none" (sign-in with an empty User-Agent instead of createSession)
and "does not fail the request when it cannot be written" (GET /auth/me with a DB trigger that fails every update
of sessions, instead of getSessionUser on a Proxy whose update rejects).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from helpers import Session, TestUser

LAST_SEEN_SECONDS = 5 * 60  # node-reference:server/src/auth/sessions.ts
MAX_USER_AGENT_LENGTH = 200  # node-reference:server/src/auth/sessions.ts

PASSWORD = "Password-123!"


def now() -> datetime:
    return datetime.now(timezone.utc)


def minutes_ago(n: float) -> datetime:
    return now() - timedelta(minutes=n)


def aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def last_login(db, user_id: str):
    row = db.execute("select last_login_at from users where id = %s", (user_id,)).fetchone()
    return None if row[0] is None else aware(row[0])


def session_of(db, user_id: str) -> dict:
    row = db.execute(
        "select user_agent, created_at, last_seen_at from sessions where user_id = %s", (user_id,)
    ).fetchone()
    return {"user_agent": row[0], "created_at": aware(row[1]), "last_seen_at": aware(row[2])}


def set_last_seen(db, user_id: str, when: datetime) -> None:
    db.execute("update sessions set last_seen_at = %s where user_id = %s", (when, user_id))


def new_account(s: Session, db, email: str) -> str:
    """An account nobody has signed in to: a row QBase already had, which QAuth (knowing the person, with the
    address verified) links at their first sign-in."""
    row = db.execute("insert into users (email) values (%s) returning id", (email,)).fetchone()
    s.fake.add_person(email, PASSWORD)
    return str(row[0])


def sign_in(s: Session, email: str, headers: dict | None = None, password: str = PASSWORD) -> httpx.Response:
    return s.client.post("/auth/login", headers=headers or {}, json={"email": email, "password": password})


@pytest.fixture(scope="module")
def admin(module_session: Session) -> TestUser:
    return module_session.register_user("admin@example.com")


class TestSignInTracking:
    """describe('sign-in tracking') > describe('last sign-in')"""

    def test_is_set_when_the_first_admin_signs_in(self, module_session, admin, db):
        at = last_login(db, admin.id)
        assert at is not None
        assert abs(now() - at) < timedelta(seconds=60)

    def test_is_empty_for_an_account_nobody_has_signed_in_to(self, module_session, admin, db):
        uid = new_account(module_session, db, "fresh@example.com")
        assert last_login(db, uid) is None

    def test_is_set_by_a_sign_in_and_moves_forward_on_the_next_one(self, module_session, admin, db):
        uid = new_account(module_session, db, "ann@example.com")
        assert sign_in(module_session, "ann@example.com").status_code == 200
        first = last_login(db, uid)
        assert first is not None

        db.execute("update users set last_login_at = %s where id = %s", (minutes_ago(30), uid))
        assert sign_in(module_session, "ann@example.com").status_code == 200
        second = last_login(db, uid)
        assert second > now() - timedelta(seconds=60)

    def test_is_not_set_by_a_wrong_password(self, module_session, admin, db):
        uid = new_account(module_session, db, "bob@example.com")
        res = sign_in(module_session, "bob@example.com", {}, "not-the-password")
        assert res.status_code == 401
        assert last_login(db, uid) is None

    def test_is_not_set_for_a_disabled_account(self, module_session, admin, db):
        uid = new_account(module_session, db, "dave@example.com")
        module_session.client.patch(f"/admin/users/{uid}", headers=admin.headers, json={"isActive": False})
        assert sign_in(module_session, "dave@example.com").status_code == 401
        assert last_login(db, uid) is None


class TestTheBrowserKeptOnTheSession:
    """describe('the browser kept on the session')"""

    def test_is_stored_with_the_session_and_with_when_it_started(self, module_session, admin, db):
        uid = new_account(module_session, db, "carol@example.com")
        sign_in(module_session, "carol@example.com", {"user-agent": "Firefox/130 test"})
        row = session_of(db, uid)
        assert row["user_agent"] == "Firefox/130 test"
        assert abs(now() - row["created_at"]) < timedelta(seconds=60)
        assert abs(row["last_seen_at"] - row["created_at"]) < timedelta(seconds=60)

    def test_is_cut_to_200_characters(self, module_session, admin, db):
        uid = new_account(module_session, db, "long@example.com")
        agent = "x" * (MAX_USER_AGENT_LENGTH + 100)
        sign_in(module_session, "long@example.com", {"user-agent": agent})
        row = session_of(db, uid)
        assert len(row["user_agent"]) == MAX_USER_AGENT_LENGTH
        assert row["user_agent"] == agent[:MAX_USER_AGENT_LENGTH]

    def test_is_empty_when_the_browser_sent_none(self, module_session, admin, db):
        uid = new_account(module_session, db, "quiet@example.com")
        # httpx always sends a User-Agent, so the nearest thing to "none" is an empty one (kept as NULL like none)
        sign_in(module_session, "quiet@example.com", {"user-agent": ""})
        assert session_of(db, uid)["user_agent"] is None

    def test_is_not_changed_by_later_requests(self, module_session, admin, db):
        uid = new_account(module_session, db, "steady@example.com")
        res = sign_in(module_session, "steady@example.com", {"user-agent": "Original/1"})
        cookie = f"qbase_session={res.cookies.get('qbase_session')}"
        set_last_seen(db, uid, minutes_ago(10))
        module_session.client.get("/auth/me", headers={"cookie": cookie, "user-agent": "Different/2"})
        assert session_of(db, uid)["user_agent"] == "Original/1"


class TestWhenTheSessionWasLastUsed:
    """describe('when the session was last used'): its own account and session, made once (beforeAll)"""

    @pytest.fixture(scope="class")
    @staticmethod
    def account(module_session: Session, admin: TestUser, database_url: str):
        import psycopg

        with psycopg.connect(database_url, autocommit=True) as conn:
            uid = new_account(module_session, conn, "seen@example.com")
            res = sign_in(module_session, "seen@example.com")
            cookie = f"qbase_session={res.cookies.get('qbase_session')}"
        return {"id": uid, "cookie": cookie}

    @staticmethod
    def me(s: Session, account, headers: dict | None = None) -> httpx.Response:
        return s.client.get("/auth/me", headers={"cookie": account["cookie"]} if headers is None else headers)

    def test_is_written_when_it_is_older_than_the_interval(self, module_session, account, db):
        assert LAST_SEEN_SECONDS == 300
        set_last_seen(db, account["id"], minutes_ago(10))
        assert self.me(module_session, account).status_code == 200
        seen = session_of(db, account["id"])["last_seen_at"]
        assert now() - seen < timedelta(seconds=60)

    def test_is_left_alone_when_it_is_more_recent_than_that(self, module_session, account, db):
        recent = minutes_ago(1)
        set_last_seen(db, account["id"], recent)
        assert self.me(module_session, account).status_code == 200
        assert session_of(db, account["id"])["last_seen_at"] == recent

    def test_is_checked_against_the_interval_not_the_first_request_after_it(self, module_session, account, db):
        just_inside = now() - timedelta(seconds=LAST_SEEN_SECONDS - 30)
        set_last_seen(db, account["id"], just_inside)
        self.me(module_session, account)
        assert session_of(db, account["id"])["last_seen_at"] == just_inside

    def test_settles_on_a_recent_time_when_several_requests_arrive_together(self, module_session, account, db):
        set_last_seen(db, account["id"], minutes_ago(20))

        def one(_):
            # a client of its own per request, so they really are concurrent
            return httpx.get(
                f"{module_session.base_url}/auth/me", headers={"cookie": account["cookie"]}, timeout=30
            ).status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            codes = list(pool.map(one, range(8)))
        assert codes == [200] * 8
        seen = session_of(db, account["id"])["last_seen_at"]
        assert now() - seen < timedelta(seconds=60)

    def test_is_not_touched_by_a_request_that_has_no_session(self, module_session, account, db):
        before = session_of(db, account["id"])["last_seen_at"]
        assert self.me(module_session, account, {}).status_code == 401
        assert session_of(db, account["id"])["last_seen_at"] == before

    def test_does_not_fail_the_request_when_it_cannot_be_written(self, module_session, account, db):
        old = minutes_ago(20)
        set_last_seen(db, account["id"], old)
        # the same database, except that every update of a session fails (Node swapped in a failing `update`)
        db.execute(
            "create or replace function fail_session_update() returns trigger language plpgsql as "
            "$$ begin raise exception 'disk full'; end $$"
        )
        db.execute(
            "create trigger fail_session_update before update on sessions "
            "for each row execute function fail_session_update()"
        )
        try:
            res = self.me(module_session, account)
            assert res.status_code == 200
            assert res.json()["email"] == "seen@example.com"
        finally:
            db.execute("drop trigger fail_session_update on sessions")
            db.execute("drop function fail_session_update()")
