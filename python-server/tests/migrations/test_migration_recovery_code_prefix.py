"""Port of node-reference:server/test/migration-recovery-code-prefix.test.ts (2 cases): migration 0026 against recovery codes stored
the old ways, in its own throwaway database (migration_runner.py applies the drizzle SQL files)."""

from __future__ import annotations

import pytest

from migration_runner import throwaway_db

MIGRATION = "0026_recovery_code_hash_prefix"


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_mig_recovery_prefix") as m:
        m.up_before(MIGRATION)
        users = m.rows(
            "insert into users (email, password_hash, is_admin) values ('a@example.com', 'x', true), "
            "('b@example.com', 'x', false) returning id, email"
        )
        a = next(r["id"] for r in users if r["email"] == "a@example.com")
        b = next(r["id"] for r in users if r["email"] == "b@example.com")
        bare = "a" * 64
        hmac = "b" * 64
        m.sql(
            "insert into mfa_recovery_codes (user_id, code_hash) values (%s, %s), (%s, %s), (%s, %s), (%s, %s)",
            (a, bare, a, hmac, a, "k1:" + hmac, b, bare),
        )
        m.up_through(MIGRATION)
        yield m


class TestMigration0026RecoveryCodeHashPrefix:
    def test_drops_every_code_stored_without_the_prefix_and_keeps_the_prefixed_ones(self, mig):
        assert mig.rows("select code_hash from mfa_recovery_codes order by code_hash") == [{"code_hash": "k1:" + "b" * 64}]

    def test_keeps_the_users(self, mig):
        assert mig.rows("select count(*)::int as n from users")[0]["n"] == 2
