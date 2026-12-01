"""New (no Node original): migration 0032 (QAuth accounts) run against a database that already holds users and sessions
in the old shape, in its own throwaway database. It stops after 0032.

0032 makes users.password_hash optional (a QAuth person has no local password), adds users.qauth_sub (unique, QAuth's
id for the person) and adds sessions.idp_refresh_enc and sessions.idp_checked_at (QAuth's refresh token for the
sign-in, encrypted, and when QAuth was last asked). The migrations are applied by migration_runner.py."""

from __future__ import annotations

import psycopg
import pytest

from migration_runner import throwaway_db

MIGRATION = "0032_qauth_accounts"


def column(mig, table: str, name: str) -> list[dict]:
    return mig.rows(
        "select data_type, is_nullable, column_default from information_schema.columns "
        "where table_schema = 'public' and table_name = %s and column_name = %s",
        (table, name),
    )


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_mig_qauth_accounts") as m:
        m.up_before(MIGRATION)
        # local accounts in the old shape, one with a session
        m.sql(
            "insert into users (email, password_hash, is_admin) values "
            "('a@example.com', 'hash-a', true), ('b@example.com', 'hash-b', false)"
        )
        m.sql(
            "insert into sessions (id, user_id, expires_at) "
            "select 'sess-a', id, now() + interval '1 day' from users where email = 'a@example.com'"
        )
        assert column(m, "users", "qauth_sub") == []
        assert column(m, "sessions", "idp_refresh_enc") == []
        assert column(m, "users", "password_hash")[0]["is_nullable"] == "NO"
        m.up_through(MIGRATION)
        yield m


class TestMigration0032QauthAccounts:
    def test_lets_the_password_hash_be_null_a_qauth_person_has_no_local_password(self, mig):
        assert column(mig, "users", "password_hash")[0]["is_nullable"] == "YES"
        made = mig.rows("insert into users (email) values ('q@example.com') returning password_hash")
        assert made == [{"password_hash": None}]

    def test_adds_a_nullable_text_qauth_sub_with_no_default(self, mig):
        assert column(mig, "users", "qauth_sub") == [{"data_type": "text", "is_nullable": "YES", "column_default": None}]

    def test_keeps_qauth_sub_unique_but_allows_many_accounts_without_one(self, mig):
        mig.sql("insert into users (email, qauth_sub) values ('s1@example.com', 'sub-1')")
        with pytest.raises(psycopg.errors.UniqueViolation, match="users_qauth_sub_unique"):
            mig.sql("insert into users (email, qauth_sub) values ('s2@example.com', 'sub-1')")
        # the failed insert aborted nothing for later rows: two accounts with no sub are fine
        mig.sql("insert into users (email) values ('n1@example.com'), ('n2@example.com')")
        assert mig.rows("select count(*)::int as n from users where qauth_sub is null and email like 'n%'")[0]["n"] == 2

    def test_adds_two_nullable_columns_to_sessions_for_the_refresh_token_and_the_last_check(self, mig):
        assert column(mig, "sessions", "idp_refresh_enc") == [
            {"data_type": "text", "is_nullable": "YES", "column_default": None}
        ]
        assert column(mig, "sessions", "idp_checked_at") == [
            {"data_type": "timestamp with time zone", "is_nullable": "YES", "column_default": None}
        ]

    def test_leaves_the_old_accounts_and_sessions_as_they_were(self, mig):
        assert mig.rows(
            "select email, password_hash, is_admin, qauth_sub from users where email like '%@example.com' "
            "and email in ('a@example.com', 'b@example.com') order by email"
        ) == [
            {"email": "a@example.com", "password_hash": "hash-a", "is_admin": True, "qauth_sub": None},
            {"email": "b@example.com", "password_hash": "hash-b", "is_admin": False, "qauth_sub": None},
        ]
        assert mig.rows("select id, idp_refresh_enc, idp_checked_at from sessions where id = 'sess-a'") == [
            {"id": "sess-a", "idp_refresh_enc": None, "idp_checked_at": None}
        ]

    def test_still_deletes_a_persons_sessions_with_the_person(self, mig):
        mig.sql("update sessions set idp_refresh_enc = 'sealed' where id = 'sess-a'")
        mig.sql("delete from users where email = 'a@example.com'")
        assert mig.rows("select count(*)::int as n from sessions where id = 'sess-a'")[0]["n"] == 0
