"""Port of node-reference:server/test/migration-model-review.test.ts (8 cases): migration 0015 (model review) run against a database
that already holds data in the old shape. Each group gets its own throwaway database; it stops after 0015, so later
migrations never change what this test checks. migration_runner.py applies the drizzle SQL files."""

from __future__ import annotations

import psycopg
import pytest

from migration_runner import Migrator, throwaway_db

MIGRATION = "0015_model_review"


def old_shape_db(name: str, extra_emails: tuple[str, ...] = ()):
    """A new database brought up to the shape just before 0015, holding sample data (a context manager)."""
    import contextlib

    @contextlib.contextmanager
    def make():
        with throwaway_db(name) as m:
            m.up_before(MIGRATION)
            users = m.rows(
                "insert into users (email, password_hash, is_admin) values ('a@example.com', 'x', true), "
                "('b@example.com', 'x', false) returning id"
            )
            for email in extra_emails:
                m.sql("insert into users (email, password_hash) values (%s, 'x')", (email,))
            a = users[0]["id"]
            project = m.rows("insert into projects (name, slug) values ('P', 'p') returning id")[0]["id"]
            diagram = m.rows(
                "insert into diagrams (owner_id, project_id, title, content) values (%s, %s, 'D', '{}') returning id",
                (a, project),
            )[0]["id"]
            m.sql(
                "insert into drift_reports (diagram_id, status, trigger) values (%s, 'clean', 'manual'), "
                "(%s, 'drifted', 'schedule')",
                (diagram, diagram),
            )
            # three audit rows, then the newest is purged: the sequence is now ahead of the highest id, and the
            # migration must keep it there
            m.sql(
                "insert into audit_log (user_id, action, diagram_id) values (%s, 'user.register', null), "
                "(%s, 'diagram.create', %s), (%s, 'diagram.update', %s)",
                (a, a, diagram, a, diagram),
            )
            m.sql("delete from audit_log where id = 3")
            m.user_id, m.diagram_id = a, diagram
            yield m

    return make()


def column(m: Migrator, table: str, name: str) -> dict:
    return m.rows(
        "select data_type, udt_name, is_identity, identity_generation from information_schema.columns "
        "where table_schema = 'public' and table_name = %s and column_name = %s",
        (table, name),
    )[0]


def index_names(m: Migrator) -> list[str]:
    return [r["indexname"] for r in m.rows("select indexname from pg_indexes where schemaname = 'public'")]


class TestMigration0015ModelReview:
    def test_starts_from_the_old_shape(self):
        with old_shape_db("qbase_mig_old") as m:
            assert column(m, "audit_log", "id")["data_type"] == "integer"
            assert column(m, "drift_reports", "trigger")["data_type"] == "text"
            assert "audit_log_at_idx" in index_names(m)
            assert "users_email_lower_idx" not in index_names(m)


@pytest.fixture(scope="class")
def data_db():
    with old_shape_db("qbase_mig_data") as m:
        m.up_through(MIGRATION)
        yield m


@pytest.mark.usefixtures("data_db")
class TestOnADatabaseThatHoldsData:
    # the cases run in order over one migrated database, as in Node (the second one hands out id 4)
    def test_keeps_every_audit_row_and_its_id(self, data_db):
        assert data_db.rows("select id::text, action from audit_log order by id") == [
            {"id": "1", "action": "user.register"},
            {"id": "2", "action": "diagram.create"},
        ]

    def test_makes_audit_log_id_a_bigint_identity_that_carries_on_after_the_old_sequence(self, data_db):
        col = column(data_db, "audit_log", "id")
        assert col["data_type"] == "bigint"
        assert col["is_identity"] == "YES"
        assert col["identity_generation"] == "ALWAYS"
        # id 3 was purged but is not handed out again
        rows = data_db.rows(
            "insert into audit_log (user_id, action) values (%s, 'user.update') returning id::text", (data_db.user_id,)
        )
        assert rows[0]["id"] == "4"

    def test_refuses_an_id_chosen_by_the_caller(self, data_db):
        with pytest.raises(psycopg.Error) as err:
            data_db.sql("insert into audit_log (id, user_id, action) values (99, %s, 'user.update')", (data_db.user_id,))
        assert err.value.sqlstate == "428C9"

    def test_turns_drift_reports_trigger_into_an_enum_and_keeps_both_old_values(self, data_db):
        assert column(data_db, "drift_reports", "trigger")["udt_name"] == "drift_trigger"
        rows = data_db.rows("select trigger::text as trigger from drift_reports order by status")
        assert [r["trigger"] for r in rows] == ["manual", "schedule"]
        with pytest.raises(psycopg.Error) as err:
            data_db.sql(
                "insert into drift_reports (diagram_id, status, trigger) values (%s, 'clean', 'hourly')",
                (data_db.diagram_id,),
            )
        assert err.value.sqlstate == "22P02"

    def test_refuses_a_second_account_that_differs_only_by_letter_case(self, data_db):
        with pytest.raises(psycopg.Error) as err:
            data_db.sql("insert into users (email, password_hash) values ('A@Example.com', 'x')")
        assert err.value.sqlstate == "23505"
        assert err.value.diag.constraint_name == "users_email_lower_idx"

    def test_adds_the_new_indexes_and_drops_the_one_it_replaces(self, data_db):
        names = index_names(data_db)
        for name in (
            "sessions_user_idx",
            "diagrams_project_idx",
            "diagrams_owner_idx",
            "share_links_diagram_idx",
            "snapshots_published_by_idx",
            "audit_log_at_id_idx",
            "audit_log_action_at_idx",
            "users_email_lower_idx",
        ):
            assert name in names
        assert "audit_log_at_idx" not in names


class TestWhenTwoAccountsShareAnEmailApartFromLetterCase:
    def test_stops_with_a_plain_message_keeps_no_email_in_it_and_changes_nothing(self):
        with old_shape_db("qbase_mig_clash", ("Clash@example.com", "clash@example.com")) as m:
            with pytest.raises(psycopg.Error) as err:
                m.up_through(MIGRATION)
            message = str(err.value)
            assert "more than one account" in message
            assert "clash@example.com" not in message.lower()

            # the migration ran in one transaction, so it left the old shape intact
            assert column(m, "audit_log", "id")["data_type"] == "integer"
            assert "users_email_lower_idx" not in index_names(m)
            assert m.rows("select 1 from pg_type where typname = 'drift_trigger'") == []
