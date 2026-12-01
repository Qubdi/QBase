"""Port of node-reference:server/test/migration-must-change-password.test.ts (4 cases): migration 0017 (users.must_change_password)
run against a database that already holds users in the old shape, in its own throwaway database. It stops after 0017.
The migrations are applied by migration_runner.py (the drizzle SQL files, one transaction)."""

from __future__ import annotations

import psycopg
import pytest

from migration_runner import throwaway_db

MIGRATION = "0017_users_must_change_password"


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_mig_must_change_pw") as m:
        m.up_before(MIGRATION)
        # accounts in the old shape: an admin and two members
        m.sql(
            "insert into users (email, password_hash, is_admin) values "
            "('a@example.com', 'x', true), ('b@example.com', 'x', false), ('c@example.com', 'x', false)"
        )
        old = m.rows(
            "select 1 from information_schema.columns where table_name = 'users' and column_name = 'must_change_password'"
        )
        assert len(old) == 0
        m.up_through(MIGRATION)
        yield m


class TestMigration0017UsersMustChangePassword:
    def test_adds_a_boolean_that_cannot_be_null_and_defaults_to_false(self, mig):
        rows = mig.rows(
            "select data_type, is_nullable, column_default from information_schema.columns "
            "where table_schema = 'public' and table_name = 'users' and column_name = 'must_change_password'"
        )
        assert rows == [{"data_type": "boolean", "is_nullable": "NO", "column_default": "false"}]

    def test_leaves_every_existing_account_unflagged_nobody_is_forced_to_change_a_password(self, mig):
        assert mig.rows("select count(*)::int as n from users where must_change_password")[0]["n"] == 0
        assert mig.rows("select count(*)::int as n from users")[0]["n"] == 3

    def test_keeps_the_old_data_as_it_was(self, mig):
        assert mig.rows("select email, is_admin from users order by email") == [
            {"email": "a@example.com", "is_admin": True},
            {"email": "b@example.com", "is_admin": False},
            {"email": "c@example.com", "is_admin": False},
        ]

    def test_defaults_a_new_account_to_false_and_refuses_null(self, mig):
        made = mig.rows(
            "insert into users (email, password_hash) values ('d@example.com', 'x') returning must_change_password"
        )
        assert made[0]["must_change_password"] is False
        with pytest.raises(psycopg.errors.NotNullViolation, match="null value"):
            mig.sql("insert into users (email, password_hash, must_change_password) values ('e@example.com', 'x', null)")
