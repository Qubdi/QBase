"""Port of node-reference:server/test/migration-two-factor.test.ts (4 cases): migration 0020 (two-factor) run against a database that
already holds users in the old shape, in its own throwaway database (migration_runner.py applies the drizzle SQL
files). Postgres error messages carry the constraint names the cases match on."""

from __future__ import annotations

import psycopg
import pytest

from migration_runner import throwaway_db

MIGRATION = "0020_two_factor"


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_mig_two_factor") as m:
        m.up_before(MIGRATION)
        m.sql(
            "insert into users (email, password_hash, is_admin) values ('a@example.com', 'x', true), "
            "('b@example.com', 'x', false)"
        )
        m.up_through(MIGRATION)
        yield m


class TestMigration0020TwoFactor:
    def test_leaves_every_existing_account_with_two_factor_off_and_keeps_their_data(self, mig):
        assert mig.rows("select email, mfa_secret_enc, mfa_enabled_at, mfa_last_step from users order by email") == [
            {"email": "a@example.com", "mfa_secret_enc": None, "mfa_enabled_at": None, "mfa_last_step": None},
            {"email": "b@example.com", "mfa_secret_enc": None, "mfa_enabled_at": None, "mfa_last_step": None},
        ]

    def test_refuses_to_switch_two_factor_on_without_a_secret(self, mig):
        with pytest.raises(psycopg.errors.CheckViolation, match="users_mfa_secret_when_enabled"):
            mig.sql("update users set mfa_enabled_at = now() where email = 'a@example.com'")
        mig.sql("update users set mfa_secret_enc = 'v1:x', mfa_enabled_at = now() where email = 'a@example.com'")
        mig.sql("update users set mfa_secret_enc = null, mfa_enabled_at = null where email = 'a@example.com'")

    def test_keeps_one_recovery_code_hash_once_per_user_and_deletes_them_with_the_user(self, mig):
        user_id = mig.rows("select id from users where email = 'b@example.com'")[0]["id"]
        mig.sql("insert into mfa_recovery_codes (user_id, code_hash) values (%s, 'h1')", (user_id,))
        with pytest.raises(psycopg.errors.UniqueViolation, match="mfa_recovery_codes_user_hash_idx"):
            mig.sql("insert into mfa_recovery_codes (user_id, code_hash) values (%s, 'h1')", (user_id,))
        mig.sql("insert into mfa_challenges (id, user_id, expires_at) values ('t', %s, now())", (user_id,))
        mig.sql("delete from users where id = %s", (user_id,))
        assert mig.rows("select 1 from mfa_recovery_codes") == []
        assert mig.rows("select 1 from mfa_challenges") == []

    def test_refuses_a_negative_attempt_count(self, mig):
        user_id = mig.rows("select id from users where email = 'a@example.com'")[0]["id"]
        with pytest.raises(psycopg.errors.CheckViolation, match="mfa_challenges_attempts_nonneg"):
            mig.sql(
                "insert into mfa_challenges (id, user_id, expires_at, attempts) values ('n', %s, now(), -1)", (user_id,)
            )
