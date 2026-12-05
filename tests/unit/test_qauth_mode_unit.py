"""Port of node-reference:server/test/qauth-mode.test.ts (11 cases). White-box: qbase.auth.qauth, qbase.config,
qbase.main.

QBase with AUTH_PROVIDER=qauth: QAuth knows the people, QBase keeps its own roles and opens its own session once QAuth
has vouched for the person.

Contract: `qauth.QauthError(status, code, retry_after=None, extra=None)` is the exception a QAuth client raises
(`.status`, `.code`, `.retry_after`, `.extra`). A QAuth client is any object with async `login(email, password, ip)`
-> {"kind": "ok", "tokens"} | {"kind": "mfa", "ticket"}, `verify_mfa(ticket, code)`, `refresh(refresh_token)`,
`me(access_token)` -> {"id", "email", "displayName", "emailVerified"}, `logout(access_token)`, `change_password(
access_token, current, next)` and `step_up(access_token, password, code)`; tokens are {"accessToken", "refreshToken",
"mustChangePassword", "mfaEnrollmentRequired"} (TS keys). `config.load_config(env: dict)` returns the config and
`main.create_app(config, qauth=client)` (async) returns an ASGI app with an awaitable `close()`; the database is the
one in `config`, columns are the SQL snake_case ones (qauth_sub, idp_refresh_enc, idp_checked_at, ...).
The app runs in this process but talks to QAuth the way it does in production: through its real HTTP client to the
fake QAuth server of tests/fake_qauth (the same one the black-box suite uses), controlled with helpers.FakeQauth.
Every test builds its own app and people from an empty database and a reset fake: none depends on another.
"""

from __future__ import annotations

import asyncio

import httpx
import psycopg
import pytest
from psycopg.rows import dict_row

from helpers import FakeQauth, impl

TEST_QAUTH_CLIENT_ID = "c_qbase_test"  # the client id tests/fake_qauth is started with (tests/conftest.py)

PASSWORD = "Pw-from-QAuth-1!"




class Ctx:
    """The app, the fake QAuth it talks to over HTTP, a loop to run them on and SQL for what the tests read or change."""

    def __init__(self, database_url: str, qauth: FakeQauth) -> None:
        self.loop = asyncio.new_event_loop()
        self.qauth = qauth
        qauth.reset()
        self.conn = psycopg.connect(database_url, autocommit=True, row_factory=dict_row)
        # createTestApp(reset=true) wipes the data the earlier tests left
        self.conn.execute("truncate users, rate_counters cascade")
        config = impl("qbase.config").load_config(
            {
                "DATABASE_URL": database_url,
                "LOG_LEVEL": "silent",
                "SECRETS_KEY": "k" * 32,
                "QAUTH_URL": qauth.url,
                "QAUTH_CLIENT_ID": TEST_QAUTH_CLIENT_ID,
            }
        )
        self.app = self.run(impl("qbase.main").create_app(config))

    def run(self, coro):
        return self.loop.run_until_complete(coro)

    def request(self, method, url, **kwargs):
        # remoteAddress of app.inject: the address the browser came from
        async def go():
            transport = httpx.ASGITransport(app=self.app, client=("203.0.113.7", 50000))
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
                return await client.request(method, url, **kwargs)

        return self.run(go())

    def rows(self, sql, params=()):
        return self.conn.execute(sql, params).fetchall()

    def user(self, email):
        return self.rows("select * from users where email = %s", (email,))[0]

    def sign_in(self, email, password=PASSWORD):
        res = self.request("POST", "/auth/login", json={"email": email, "password": password})
        token = res.cookies.get("qbase_session")
        return res, (f"qbase_session={token}" if token else "")

    def me(self, cookie):
        return self.request("GET", "/auth/me", headers={"cookie": cookie})

    def admin(self):
        """ann, the first person in, so the administrator; returns her cookie. Bob (not an administrator) is made too."""
        self.qauth.add_person("ann@example.com", PASSWORD)
        _, cookie = self.sign_in("ann@example.com")
        self.qauth.add_person("bob@example.com", PASSWORD)
        self.sign_in("bob@example.com")
        return cookie

    def close(self):
        self.run(self.app.close())
        self.conn.close()
        self.loop.close()


@pytest.fixture
def ctx(database_url, fake_qauth):
    context = Ctx(database_url, fake_qauth)
    yield context
    context.close()


class TestAuthProviderQauth:
    def test_has_no_setup_form_no_sign_up_and_no_two_factor_of_its_own(self, ctx):
        status = ctx.request("GET", "/auth/setup-status").json()
        assert status["needsSetup"] is False
        assert status["mfaAvailable"] is False
        assert status["authProvider"] == "qauth"
        signup = ctx.request("POST", "/auth/register", json={"email": "x@example.com", "password": "Whatever-123!"})
        assert signup.status_code == 403
        mfa = ctx.request("GET", "/auth/mfa")
        assert mfa.status_code == 404

    def test_signs_a_person_in_through_qauth_the_first_one_becomes_the_admin_the_next_ones_do_not(self, ctx):
        ann_id = ctx.qauth.add_person("ann@example.com", PASSWORD)["id"]
        ctx.qauth.add_person("bob@example.com", PASSWORD)
        ann_res, ann_cookie = ctx.sign_in("ann@example.com")
        assert ann_res.status_code == 200
        body = ann_res.json()
        assert body["email"] == "ann@example.com"
        assert body["isAdmin"] is True
        assert body["mfaEnabled"] is False
        bob_res, _ = ctx.sign_in("bob@example.com")
        assert bob_res.json()["isAdmin"] is False
        assert ctx.me(ann_cookie).json()["email"] == "ann@example.com"
        # QBase keeps the account, not the password
        row = ctx.user("ann@example.com")
        assert row["password_hash"] is None
        assert row["qauth_sub"] == ann_id
        # the same person again is the same account
        ctx.sign_in("ann@example.com")
        assert len(ctx.rows("select id from users where email = %s", ("ann@example.com",))) == 1
        # QAuth is told which address the browser came from, for its own limits
        assert "203.0.113.7" in ctx.qauth.seen()["ips"]

    def test_answers_a_wrong_password_a_lockout_and_a_qauth_that_is_down_the_way_the_screens_expect(self, ctx):
        ctx.qauth.add_person("ann@example.com", PASSWORD)
        assert ctx.sign_in("ann@example.com", "wrong")[0].status_code == 401
        assert ctx.sign_in("ann@example.com", "wrong")[0].json() == {"error": "invalid_credentials"}
        ctx.qauth.state(locked=True)
        locked, _ = ctx.sign_in("ann@example.com")
        assert locked.status_code == 429
        assert locked.headers["retry-after"] == "30"
        ctx.qauth.state(locked=False)
        ctx.qauth.state(down=True)
        assert ctx.sign_in("ann@example.com")[0].status_code == 503

    def test_does_the_second_step_at_qauth(self, ctx):
        ctx.qauth.add_person("mia@example.com", PASSWORD, mfaCode="123456")
        first, first_cookie = ctx.sign_in("mia@example.com")
        assert first.json()["mfaRequired"] is True
        assert first_cookie == ""
        challenge = first.json()["challenge"]
        bad = ctx.request("POST", "/auth/login/mfa", json={"challenge": challenge, "code": "000000"})
        assert bad.status_code == 401
        assert bad.json() == {"error": "invalid_code"}
        good = ctx.request("POST", "/auth/login/mfa", json={"challenge": challenge, "code": "123456"})
        assert good.status_code == 200
        assert good.json()["email"] == "mia@example.com"
        assert good.cookies.get("qbase_session") is not None

    def test_links_a_local_account_with_the_same_address_once_qauth_has_verified_it_and_not_before(self, ctx):
        local = ctx.rows(
            "insert into users (email, password_hash, is_admin) values (%s, %s, %s) returning id",
            ("old@example.com", "x", False),
        )
        ctx.qauth.add_person("old@example.com", PASSWORD, verified=False)
        ended_before = len(ctx.qauth.seen()["loggedOut"])
        refused, _ = ctx.sign_in("old@example.com")
        assert refused.status_code == 403
        assert refused.json() == {"error": "account_exists"}
        assert len(ctx.qauth.seen()["loggedOut"]) == ended_before + 1  # the QAuth sign-in made for it is ended
        ctx.qauth.add_person("old@example.com", PASSWORD, verified=True)
        ok, _ = ctx.sign_in("old@example.com")
        assert ok.status_code == 200
        assert ok.json()["id"] == str(local[0]["id"])  # the same account: its projects and diagrams carry over

    def test_keeps_a_disabled_account_out_like_a_wrong_password(self, ctx):
        ctx.qauth.add_person("dis@example.com", PASSWORD)
        ctx.sign_in("dis@example.com")
        ctx.conn.execute("update users set is_active = false where email = %s", ("dis@example.com",))
        res, _ = ctx.sign_in("dis@example.com")
        assert res.status_code == 401
        assert res.json() == {"error": "invalid_credentials"}

    def test_asks_qauth_now_and_then_and_ends_the_session_when_qauth_says_the_person_is_not_signed_in_there(self, ctx):
        ctx.qauth.add_person("liv@example.com", PASSWORD)
        _, cookie = ctx.sign_in("liv@example.com")
        liv = ctx.user("liv@example.com")

        def session_of():
            rows = ctx.rows("select * from sessions where user_id = %s", (liv["id"],))
            return rows[0] if rows else None

        before = session_of()
        assert ctx.me(cookie).status_code == 200  # not due yet: QAuth is not asked

        def age():
            ctx.conn.execute(
                "update sessions set idp_checked_at = now() - interval '10 minutes' where user_id = %s", (liv["id"],)
            )

        # due, but QAuth cannot be reached: the session stays usable
        age()
        ctx.qauth.state(down=True)
        assert ctx.me(cookie).status_code == 200
        ctx.qauth.state(down=False)
        # QAuth is not asked again at once (SRV-053): the back-off has to pass first
        age()
        assert ctx.me(cookie).status_code == 200
        assert session_of()["idp_refresh_enc"] == before["idp_refresh_enc"]
        ctx.app.qauth.down_until = 0.0  # the app's own back-off after an unreachable QAuth, passed
        # due and QAuth answers: the refresh token is replaced
        age()
        assert ctx.me(cookie).status_code == 200
        assert session_of()["idp_refresh_enc"] != before["idp_refresh_enc"]
        # the person signs out at QAuth (or changes their password there, or is disabled)
        ctx.qauth.end_sign_ins("liv@example.com")
        age()
        assert ctx.me(cookie).status_code == 401
        assert session_of() is None

    def test_signs_out_at_qauth_too(self, ctx):
        ctx.qauth.add_person("out@example.com", PASSWORD)
        _, cookie = ctx.sign_in("out@example.com")
        ended_before = len(ctx.qauth.seen()["loggedOut"])
        res = ctx.request("POST", "/auth/logout", headers={"cookie": cookie})
        assert res.status_code == 200
        assert len(ctx.qauth.seen()["loggedOut"]) == ended_before + 1
        assert ctx.me(cookie).status_code == 401

    def test_changes_the_password_at_qauth(self, ctx):
        ctx.qauth.add_person("pw@example.com", PASSWORD)
        _, cookie = ctx.sign_in("pw@example.com")

        def change(current_password, new_password):
            return ctx.request(
                "POST", "/auth/change-password", headers={"cookie": cookie},
                json={"currentPassword": current_password, "newPassword": new_password},
            )

        assert change("wrong", "A-new-long-password-1!").status_code == 403
        weak = change("Pw-from-QAuth-1!", "short")
        assert weak.status_code == 400
        assert weak.json()["error"] == "weak_password"
        assert change("Pw-from-QAuth-1!", "A-new-long-password-1!").status_code == 200
        # QAuth holds the new password now, and no longer the old one
        assert ctx.sign_in("pw@example.com", "A-new-long-password-1!")[0].status_code == 200
        assert ctx.sign_in("pw@example.com", PASSWORD)[0].status_code == 401

    def test_leaves_passwords_to_qauth_no_resetting_them_here(self, ctx):
        admin_cookie = ctx.admin()
        bob = ctx.user("bob@example.com")
        reset = ctx.request(
            "PATCH", f"/admin/users/{bob['id']}", headers={"cookie": admin_cookie},
            json={"password": "Another-long-pass-1!"},
        )
        assert reset.status_code == 409

    def test_makes_a_person_at_qauth_with_the_password_given_and_then_their_account_here(self, ctx):
        admin_cookie = ctx.admin()

        def create(**extra):
            return ctx.request(
                "POST", "/admin/users", headers={"cookie": admin_cookie},
                json={"email": "New.Person@Example.com", "password": "Whatever-123!", **extra},
            )

        # QAuth wants the administrator's own password first: nothing is made without it
        assert create().json() == {"error": "step_up_required"}
        assert ctx.sign_in("new.person@example.com", "Whatever-123!")[0].status_code == 401  # unknown at QAuth yet
        assert create(adminPassword="wrong").json() == {"error": "wrong_password"}
        made = create(adminPassword="Pw-from-QAuth-1!")
        assert made.status_code == 201
        body = made.json()
        assert body["email"] == "new.person@example.com"
        assert body["isAdmin"] is False and body["isActive"] is True and body["projects"] == 0
        # the person exists at QAuth with that password, and signs in here with it
        row = ctx.user("new.person@example.com")
        # adding the person again with the same password changes nothing at QAuth and answers with the id it holds
        assert row["qauth_sub"] == ctx.qauth.add_person("new.person@example.com", "Whatever-123!")["id"]
        assert row["password_hash"] is None and row["is_admin"] is False
        res, cookie = ctx.sign_in("new.person@example.com", "Whatever-123!")
        assert res.status_code == 200 and cookie
        # the same address again
        again = create(adminPassword="Pw-from-QAuth-1!")
        assert again.status_code == 409 and again.json() == {"error": "account_exists"}

    def test_makes_an_administrator_only_here_and_refuses_a_weak_password(self, ctx):
        admin_cookie = ctx.admin()
        proof = {"adminPassword": "Pw-from-QAuth-1!"}
        weak = ctx.request(
            "POST", "/admin/users", headers={"cookie": admin_cookie},
            json={"email": "weak@example.com", "password": "short", **proof},
        )
        assert weak.status_code == 400 and weak.json()["error"] == "weak_password"
        assert ctx.rows("select 1 from users where email = %s", ("weak@example.com",)) == []
        made = ctx.request(
            "POST", "/admin/users", headers={"cookie": admin_cookie},
            json={"email": "second.admin@example.com", "password": "Whatever-123!", "isAdmin": True, **proof},
        )
        assert made.status_code == 201 and made.json()["isAdmin"] is True
        assert ctx.user("second.admin@example.com")["is_admin"] is True

    def test_refuses_when_the_admin_is_not_an_administrator_of_the_pool_at_qauth(self, ctx):
        # ann is an administrator of QBase; at QAuth she is only an administrator if QAuth says so
        admin_cookie = ctx.admin()
        ctx.qauth.add_person("ann@example.com", PASSWORD, poolAdmin=False)
        res = ctx.request(
            "POST", "/admin/users", headers={"cookie": admin_cookie},
            json={"email": "nope@example.com", "password": "Whatever-123!", "adminPassword": PASSWORD},
        )
        assert res.status_code == 403 and res.json() == {"error": "qauth_forbidden"}
        assert ctx.rows("select 1 from users where email = %s", ("nope@example.com",)) == []

    def test_says_so_when_qauth_cannot_be_reached_and_makes_no_account(self, ctx):
        admin_cookie = ctx.admin()
        ctx.qauth.state(down=True)
        res = ctx.request(
            "POST", "/admin/users", headers={"cookie": admin_cookie},
            json={"email": "down@example.com", "password": "Whatever-123!"},
        )
        assert res.status_code == 503
        ctx.qauth.state(down=False)
        assert ctx.rows("select 1 from users where email = %s", ("down@example.com",)) == []

    def test_asks_qauth_to_confirm_the_admin_before_making_another_admin(self, ctx):
        admin_cookie = ctx.admin()
        bob = ctx.user("bob@example.com")

        def promote(payload):
            return ctx.request(
                "PATCH", f"/admin/users/{bob['id']}", headers={"cookie": admin_cookie},
                json={"isAdmin": True, **payload},
            )

        assert promote({}).json() == {"error": "step_up_required"}
        assert promote({"adminPassword": "wrong"}).json() == {"error": "wrong_password"}
        ok = promote({"adminPassword": "Pw-from-QAuth-1!"})
        assert ok.status_code == 200
        # QBase's own roles: bob is an admin of QBase now, whatever QAuth thinks
        after = ctx.rows("select is_admin from users where id = %s", (bob["id"],))[0]
        assert after["is_admin"] is True
