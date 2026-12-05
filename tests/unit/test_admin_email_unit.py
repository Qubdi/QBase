"""Who becomes QBase's administrator when a person first signs in through QAuth (QBASE_ADMIN_EMAIL).

With the setting, only that address does, however early anybody else signs in (QAuth's own administrator among them).
Without it, the very first person to sign in does. The database is a small stand-in: only the lookups and the insert that
`account_for_person` makes are answered."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from helpers import impl


class FakeTx:
    def __init__(self, users: list[dict]):
        self.users = users

    async def execute(self, sql, params=None):
        return None

    async def fetchrow(self, sql, params=None):
        sql = " ".join(sql.split())
        if "where qauth_sub" in sql:
            return next((u for u in self.users if u["qauth_sub"] == params["sub"]), None)
        if "where lower(email)" in sql:
            return next((u for u in self.users if u["email"] == params["e"]), None)
        if "from users limit 1" in sql:
            return self.users[0] if self.users else None
        if sql.startswith("insert into users"):
            row = {
                "id": f"id{len(self.users) + 1}",
                "email": params["e"],
                "qauth_sub": params["sub"],
                "is_admin": params["admin"],
                "is_active": True,
            }
            self.users.append(row)
            return row
        raise AssertionError(f"unexpected query: {sql}")


class FakeDb:
    def __init__(self):
        self.users: list[dict] = []

    @asynccontextmanager
    async def transaction(self):
        yield FakeTx(self.users)


def person(n: int, email: str) -> dict:
    return {"id": f"sub{n}", "email": email, "emailVerified": True}


def sign_in(db: FakeDb, who: dict, admin_email: str = "") -> dict:
    return asyncio.run(impl("qbase.auth.qauth_session").account_for_person(db, who, admin_email))


def admin_of(db: FakeDb, email: str) -> bool:
    return next(u for u in db.users if u["email"] == email)["is_admin"]


class TestWithAnAdminEmail:
    def test_the_qauth_administrator_signing_in_first_is_not_made_an_administrator(self):
        db = FakeDb()
        sign_in(db, person(1, "root@corp.test"), "dba@corp.test")
        assert admin_of(db, "root@corp.test") is False

    def test_the_named_address_becomes_the_administrator_even_after_others(self):
        db = FakeDb()
        sign_in(db, person(1, "root@corp.test"), "dba@corp.test")
        sign_in(db, person(2, "dba@corp.test"), "dba@corp.test")
        assert admin_of(db, "dba@corp.test") is True

    def test_the_address_is_compared_without_regard_to_case_or_spaces(self):
        db = FakeDb()
        sign_in(db, person(1, " DBA@Corp.Test "), "dba@corp.test")
        assert db.users[0]["is_admin"] is True

    def test_nobody_else_becomes_an_administrator(self):
        db = FakeDb()
        for n, email in enumerate(["a@corp.test", "b@corp.test", "c@corp.test"], 1):
            sign_in(db, person(n, email), "dba@corp.test")
        assert [u["is_admin"] for u in db.users] == [False, False, False]


class TestWithoutAnAdminEmail:
    def test_the_first_person_to_sign_in_is_the_administrator_and_nobody_after_them(self):
        db = FakeDb()
        sign_in(db, person(1, "first@corp.test"))
        sign_in(db, person(2, "second@corp.test"))
        assert admin_of(db, "first@corp.test") is True
        assert admin_of(db, "second@corp.test") is False


def test_an_existing_account_keeps_its_role_when_the_same_person_signs_in_again():
    db = FakeDb()
    sign_in(db, person(1, "root@corp.test"), "dba@corp.test")
    sign_in(db, person(1, "root@corp.test"), "root@corp.test")
    assert len(db.users) == 1
    assert db.users[0]["is_admin"] is False
