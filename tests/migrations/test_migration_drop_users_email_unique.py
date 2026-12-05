"""New (no Node original): migration 0033 (drop users_email_unique) run against a database that already holds users, in its
own throwaway database. It stops after 0033.

0033 drops the unique constraint on users.email: the unique index on lower(email) (users_email_lower_idx) already refuses
the same address in any case, so the constraint only doubled the write cost."""

from __future__ import annotations

import psycopg
import pytest
from migration_runner import throwaway_db

MIGRATION = "0033_drop_users_email_unique"


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_mig_drop_email_unique") as m:
        m.up_before(MIGRATION)
        m.sql("insert into users (email) values ('a@example.com')")
        assert m.rows("select conname from pg_constraint where conname = 'users_email_unique'") != []
        m.up_through(MIGRATION)
        yield m


class TestMigration0033DropUsersEmailUnique:
    def test_drops_the_constraint_and_its_index_and_keeps_the_rows(self, mig):
        assert mig.rows("select conname from pg_constraint where conname = 'users_email_unique'") == []
        assert mig.rows("select indexname from pg_indexes where indexname = 'users_email_unique'") == []
        assert mig.rows("select email from users") == [{"email": "a@example.com"}]

    def test_still_refuses_the_same_address_in_any_case(self, mig):
        with pytest.raises(psycopg.errors.UniqueViolation, match="users_email_lower_idx"):
            mig.sql("insert into users (email) values ('A@Example.com')")
