"""Port of node-reference:server/test/auth.test.ts (21 cases): sign-in through QAuth, sessions, throttling, cookie flags. Black-box.

Sign-in is QAuth's (the fake in tests/fake_qauth stands in for it): QBase opens its own session once QAuth has
vouched, and keeps its own roles. What this file once covered about local passwords, sign-up, the setup form and
QBase's own lockout is gone with those features.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks. Notes on the mapping:
- Node's per-test `createTestApp({...})` overrides become `@pytest.mark.config(ENV=...)` (the target restarts per
  distinct setting); the cookie-flag cases that compare two settings in one test use `start_target` directly.
- `cookieSecure: true/false/'auto'` is COOKIE_SECURE; `trustProxy: true` is TRUST_PROXY=1 (one proxy: the env
  parser refuses a bare `true`), `trustProxy: false` is TRUST_PROXY=false; `authRateLimit` is AUTH_RATE_LIMIT.
- Node's default `cookieSecure` is 'auto' (the harness default is false), so the "by default" case says so.
- The `sessions` / `users` / `audit_log` reads Node made through drizzle are SQL through the `db` fixture.
"""

from __future__ import annotations

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie

import httpx
import pytest

from helpers import Session, TestUser

PASSWORD = "Password-123!"


def sign_in(session: Session, email: str, password: str = PASSWORD, headers: dict[str, str] | None = None):
    """a person QAuth knows and QBase has not met, then their sign-in request"""
    session.fake.add_person(email, password)
    return session.client.post("/auth/login", headers=headers or {}, json={"email": email, "password": password})


def set_cookies(res: httpx.Response) -> list:
    """the Set-Cookie headers of a response as morsels, in order"""
    out = []
    for raw in res.headers.get_list("set-cookie"):
        jar: SimpleCookie = SimpleCookie()
        jar.load(raw)
        out.extend(jar.values())
    return out


def cookie_named(res: httpx.Response, name: str):
    return next((c for c in set_cookies(res) if c.key == name), None)


def me(session: Session, headers: dict[str, str] | None = None) -> httpx.Response:
    return session.client.get("/auth/me", headers=headers or {})


def login(session: Session, email: str, password: str) -> httpx.Response:
    return session.client.post("/auth/login", json={"email": email, "password": password})


class TestAuth:
    """describe('auth'): one app for the whole block (Node's beforeAll), so people accumulate from case to case"""

    def test_makes_the_first_person_to_sign_in_an_admin_and_the_second_not(self, module_session: Session):
        s = module_session
        first = s.register_user("a@example.com")
        second = s.register_user("b@example.com")
        me1 = me(s, first.headers)
        me2 = me(s, second.headers)
        assert me1.json()["isAdmin"] is True
        assert me2.json()["isAdmin"] is False

    def test_sets_an_httponly_samesite_lax_cookie_and_stores_only_a_hash(self, module_session: Session, db):
        res = sign_in(module_session, "cookie@example.com")
        c = cookie_named(res, "qbase_session")
        assert c is not None
        assert c["httponly"]
        assert c["samesite"].lower() == "lax"
        ids = [r[0] for r in db.execute("select id from sessions").fetchall()]
        assert c.value not in ids

    def test_keeps_no_password_of_its_own_the_account_has_no_hash(self, module_session: Session, db):
        module_session.register_user("hash@example.com", PASSWORD)
        rows = db.execute("select password_hash, qauth_sub from users").fetchall()
        for password_hash, qauth_sub in rows:
            assert password_hash is None
            assert qauth_sub

    def test_logs_in_rejects_bad_credentials_and_logs_out(self, module_session: Session):
        s = module_session
        s.register_user("login@example.com")
        bad = login(s, "login@example.com", "wrongpassword")
        assert bad.status_code == 401
        unknown = login(s, "nobody@example.com", PASSWORD)
        assert unknown.status_code == 401

        ok = login(s, "login@example.com", PASSWORD)
        assert ok.status_code == 200
        cookie = f"qbase_session={cookie_named(ok, 'qbase_session').value}"
        assert me(s, {"cookie": cookie}).status_code == 200
        s.client.post("/auth/logout", headers={"cookie": cookie})
        assert me(s, {"cookie": cookie}).status_code == 401

    def test_returns_401_from_auth_me_without_a_session(self, module_session: Session):
        res = me(module_session)
        assert res.status_code == 401

    def test_changes_the_password_at_qauth_and_ends_any_other_session(self, module_session: Session, db):
        s = module_session
        user = s.register_user("pw@example.com")
        # signing in leaves one session per account, so plant one that predates that
        db.execute(
            "insert into sessions (id, user_id, expires_at) values (%s, %s, %s)",
            (
                hashlib.sha256(b"older-session").hexdigest(),
                user.id,
                datetime.now(UTC) + timedelta(milliseconds=3_600_000),
            ),
        )
        other_cookie = "qbase_session=older-session"

        wrong = s.client.post(
            "/auth/change-password",
            headers=user.headers,
            json={"currentPassword": "nope-nope", "newPassword": "Newpassword-1!"},
        )
        assert wrong.status_code == 403

        ok = s.client.post(
            "/auth/change-password",
            headers=user.headers,
            json={"currentPassword": PASSWORD, "newPassword": "Newpassword-1!"},
        )
        assert ok.status_code == 200
        assert me(s, user.headers).status_code == 200
        assert me(s, {"cookie": other_cookie}).status_code == 401
        res = login(s, "pw@example.com", "Newpassword-1!")
        assert res.status_code == 200

    def test_requires_login_to_change_password(self, module_session: Session):
        res = module_session.client.post(
            "/auth/change-password", json={"currentPassword": "x", "newPassword": "Newpassword-1!"}
        )
        assert res.status_code == 401

    def test_writes_an_audit_row_for_each_sign_in(self, module_session: Session, db):
        user = module_session.register_user("audit@example.com")
        rows = db.execute("select user_id, action from audit_log").fetchall()
        assert any(str(uid) == user.id and action == "user.sign_in" for uid, action in rows)


class TestNoSignUpOfItsOwn:
    """describe('no sign-up of its own')"""

    def test_answers_403_signup_disabled_before_and_after_the_first_person_has_signed_in(self, session: Session):
        def register() -> httpx.Response:
            return session.client.post(
                "/auth/register", json={"email": "second@example.com", "password": PASSWORD}
            )

        assert register().json() == {"error": "signup_disabled"}
        session.register_user("first@example.com")
        res = register()
        assert res.status_code == 403
        assert res.json() == {"error": "signup_disabled"}
        status = session.client.get("/auth/setup-status")
        assert status.json()["needsSetup"] is False


class TestAuthThrottling:
    """describe('auth throttling')"""

    @pytest.mark.config(AUTH_RATE_LIMIT="3")
    def test_limits_sign_in_and_change_password_calls_per_client_address(self, session: Session):
        user = session.register_user("a@example.com")
        # each route has its own allowance of 3 a minute (the sign-in above was one)
        codes: list[int] = []
        for _ in range(3):
            codes.append(login(session, "a@example.com", PASSWORD).status_code)
        assert codes == [200, 200, 429]

        def change(current_password: str) -> httpx.Response:
            return session.client.post(
                "/auth/change-password",
                headers=user.headers,
                json={"currentPassword": current_password, "newPassword": "Password-456!"},
            )

        results = []
        for _ in range(4):
            results.append(change("wrong-wrong").status_code)
        assert results == [401, 401, 401, 429]

    def test_answers_a_lockout_at_qauth_with_429_and_its_retry_after(self, session: Session):
        try:
            session.register_user("a@example.com")
            session.fake.state(locked=True)
            res = login(session, "a@example.com", PASSWORD)
            assert res.status_code == 429
            assert res.json()["error"] == "too_many_attempts"
            assert float(res.headers["retry-after"]) > 0
        finally:
            session.fake.state(locked=False)


def fresh_cookie_header(start_target, fake_qauth, database_url, headers=None, **env) -> str:
    """Node's `cookieOf`: a new app with these settings, one sign-in, and the Set-Cookie header it answered with.
    Used where one case compares two settings; the target is restarted per distinct setting."""
    fake_qauth.reset()
    fake_qauth.add_person("a@example.com", PASSWORD)
    with start_target(**env) as t:
        res = httpx.post(
            f"{t.base_url}/auth/login",
            headers=headers or {},
            json={"email": "a@example.com", "password": PASSWORD},
        )
    return ", ".join(res.headers.get_list("set-cookie"))


class TestSessionCookieFlags:
    """describe('session cookie flags'); the one-sign-in cases build their own app, like Node's `cookieOf`"""

    @pytest.mark.config(COOKIE_SECURE="auto")
    def test_is_httponly_and_samesite_lax_and_not_secure_on_plain_http_by_default(self, session: Session):
        # Node's default is 'auto' (no override), which the harness does not set
        cookie = ", ".join(sign_in(session, "a@example.com").headers.get_list("set-cookie"))
        assert "httponly" in cookie.lower()
        assert "samesite=lax" in cookie.lower()
        assert "secure" not in cookie.lower()

    @pytest.mark.config(COOKIE_SECURE="true")
    def test_is_secure_when_forced_on(self, session: Session):
        cookie = ", ".join(sign_in(session, "a@example.com").headers.get_list("set-cookie"))
        assert "secure" in cookie.lower()

    @pytest.mark.config(COOKIE_SECURE="false", TRUST_PROXY="1")
    def test_is_never_secure_when_forced_off_even_over_https(self, session: Session):
        cookie = ", ".join(
            sign_in(session, "a@example.com", headers={"x-forwarded-proto": "https"}).headers.get_list("set-cookie")
        )
        assert "secure" not in cookie.lower()

    def test_follows_the_forwarded_protocol_in_auto_mode_behind_a_trusted_proxy(
        self, start_target, fake_qauth, database_url
    ):
        # two different settings in one case: each gets its own target (start_target), as Node built two apps
        https = {"x-forwarded-proto": "https"}
        behind = fresh_cookie_header(
            start_target, fake_qauth, database_url, https, COOKIE_SECURE="auto", TRUST_PROXY="1"
        )
        assert "secure" in behind.lower()
        # without trust, a client-supplied header must not switch it on
        spoofed = fresh_cookie_header(
            start_target, fake_qauth, database_url, https, COOKIE_SECURE="auto", TRUST_PROXY="false"
        )
        assert "secure" not in spoofed.lower()

    class TestHostName:
        """describe('__Host- name')"""

        @pytest.mark.config(COOKIE_SECURE="true")
        def test_is_used_over_https_secure_path_no_domain_and_the_plain_named_cookie_is_cleared(
            self, session: Session
        ):
            res = sign_in(session, "a@example.com")
            fresh = cookie_named(res, "__Host-qbase_session")
            assert fresh is not None
            assert fresh["secure"]
            assert fresh["path"] == "/"
            assert not fresh["domain"]
            assert fresh["httponly"]
            old = cookie_named(res, "qbase_session")
            assert old is not None
            # an expired value: the browser drops any plain-named cookie it holds
            assert old.value == ""
            assert parsedate_to_datetime(old["expires"]).timestamp() < datetime.now(UTC).timestamp()
            # the new cookie is a session
            got = me(session, {"cookie": f"__Host-qbase_session={fresh.value}"})
            assert got.status_code == 200

        @pytest.mark.config(COOKIE_SECURE="false")
        def test_is_not_used_over_plain_http_where_a_browser_would_refuse_it(self, session: Session):
            res = sign_in(session, "a@example.com")
            assert [c.key for c in set_cookies(res)] == ["qbase_session"]

        @pytest.mark.config(COOKIE_SECURE="true")
        def test_refuses_the_plain_name_over_https_where_a_sibling_subdomain_could_have_planted_it(
            self, session: Session
        ):
            res = sign_in(session, "a@example.com")
            token = cookie_named(res, "__Host-qbase_session").value
            got = me(session, {"cookie": f"qbase_session={token}"})
            assert got.status_code == 401
            # signing out with the real cookie ends it, and both names are cleared
            out = session.client.post("/auth/logout", headers={"cookie": f"__Host-qbase_session={token}"})
            assert out.status_code == 200
            assert sorted(c.key for c in set_cookies(out)) == ["__Host-qbase_session", "qbase_session"]
            after = me(session, {"cookie": f"__Host-qbase_session={token}"})
            assert after.status_code == 401


class TestFirstSignIn:
    """describe('first sign-in')"""

    def test_creates_exactly_one_admin_when_several_first_sign_ins_arrive_together(self, session: Session, db):
        for n in range(6):
            session.fake.add_person(f"first{n}@example.com", PASSWORD)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda n: login(session, f"first{n}@example.com", PASSWORD), range(6)))
        assert [r.status_code for r in results] == [200, 200, 200, 200, 200, 200]
        rows = db.execute("select is_admin from users").fetchall()
        assert len(rows) == 6
        assert len([r for r in rows if r[0]]) == 1

    def test_makes_one_account_when_the_same_person_signs_in_twice_at_once(self, session: Session, db):
        session.fake.add_person("same@example.com", PASSWORD)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _n: login(session, "same@example.com", PASSWORD), range(2)))
        assert [r.status_code for r in results] == [200, 200]
        assert db.execute("select count(*) from users").fetchone()[0] == 1


class TestAuthAuditTrail:
    """describe('auth audit trail')"""

    @staticmethod
    def actions_of(db) -> list[str]:
        return [r[0] for r in db.execute("select action from audit_log order by id").fetchall()]

    def test_records_sign_ins_and_password_changes(self, session: Session, db):
        session.register_user("a@example.com")
        # the first sign-in made the account: that is audited too (SEC-050)
        assert self.actions_of(db) == ["user.create", "user.sign_in"]

        # the sign-in replaced the session: use the new cookie
        fresh: TestUser = session.login_user("a@example.com")

        def change(current_password: str) -> httpx.Response:
            return session.client.post(
                "/auth/change-password",
                headers=fresh.headers,
                json={"currentPassword": current_password, "newPassword": "Password-456!"},
            )

        assert change("wrong-password").status_code == 403
        assert change(PASSWORD).status_code == 200
        assert self.actions_of(db)[-3:] == [
            "user.sign_in",
            "user.password_check_failed",
            "user.password_change",
        ]
