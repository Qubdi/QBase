"""Port of node-reference:server/test/migration-audit-meta.test.ts (9 cases): migration 0016 (audit meta and sign-in tracking) run
against a database that already holds users, sessions and audit rows in the old shape. Own throwaway database; stops
after 0016. SQL only (see migration_helpers.py).
"""

from __future__ import annotations

import json

import psycopg
import pytest
from migration_helpers import apply_before, apply_through, drop_database, fresh_database, url_for

MIGRATION = "0016_audit_meta_and_sign_in_tracking"
DATABASE = "qbase_mig_audit_meta"


def column_of(conn, table: str, name: str):
    row = conn.execute(
        """select data_type, is_nullable from information_schema.columns
            where table_schema = 'public' and table_name = %s and column_name = %s""",
        (table, name),
    ).fetchone()
    return None if row is None else {"data_type": row[0], "is_nullable": row[1]}


@pytest.fixture(scope="module")
def world():
    fresh_database(DATABASE)
    with psycopg.connect(url_for(DATABASE), autocommit=True) as conn:
        apply_before(conn, MIGRATION)
        # data in the old shape
        rows = conn.execute(
            """insert into users (email, password_hash, is_admin)
               values ('a@example.com', 'x', true), ('b@example.com', 'x', false) returning id"""
        ).fetchall()
        user_id = rows[0][0]
        conn.execute(
            """insert into sessions (id, user_id, expires_at)
               values ('live', %s, now() + interval '7 days'), ('expired', %s, now() - interval '1 day')""",
            (rows[0][0], rows[1][0]),
        )
        conn.execute(
            """insert into audit_log (user_id, action)
               values (%s, 'user.register'), (%s, 'diagram.update'), (%s, 'project.create')""",
            (user_id, user_id, user_id),
        )
        assert column_of(conn, "sessions", "created_at") is None
        apply_through(conn, MIGRATION)
        # read right after the migration: the tests below insert rows, so they must not count them again later
        after = {
            "audit": conn.execute("select count(*)::int, count(meta)::int from audit_log").fetchone(),
            "users": conn.execute("select count(*)::int, count(last_login_at)::int from users").fetchone(),
            "sessions": conn.execute(
                """select id, user_agent,
                          abs(extract(epoch from now() - created_at)) < 120,
                          abs(extract(epoch from now() - last_seen_at)) < 120
                     from sessions order by id"""
            ).fetchall(),
        }
        yield {"conn": conn, "user_id": user_id, "after": after}
    drop_database(DATABASE)


def test_adds_the_five_columns_with_the_intended_nullability(world):
    conn = world["conn"]
    assert column_of(conn, "audit_log", "meta") == {"data_type": "jsonb", "is_nullable": "YES"}
    assert column_of(conn, "users", "last_login_at") == {"data_type": "timestamp with time zone", "is_nullable": "YES"}
    assert column_of(conn, "sessions", "created_at") == {"data_type": "timestamp with time zone", "is_nullable": "NO"}
    assert column_of(conn, "sessions", "last_seen_at") == {"data_type": "timestamp with time zone", "is_nullable": "NO"}
    assert column_of(conn, "sessions", "user_agent") == {"data_type": "text", "is_nullable": "YES"}


def test_keeps_every_existing_row_and_leaves_the_new_facts_empty_or_at_the_migration_day(world):
    after = world["after"]
    assert after["audit"] == (3, 0)
    assert after["users"] == (2, 0)
    assert after["sessions"] == [("expired", None, True, True), ("live", None, True, True)]


class TestAuditLogMeta:
    @staticmethod
    def insert(world, meta):
        return world["conn"].execute(
            "insert into audit_log (user_id, action, meta) values (%s, 'x', %s::jsonb)", (world["user_id"], meta)
        )

    def test_takes_nothing_or_a_small_object(self, world):
        self.insert(world, None)
        self.insert(world, '{"projectId":"p1","name":"Billing"}')

    def test_takes_a_stored_text_of_1023_and_1024_bytes_and_refuses_1025(self, world):
        # jsonb stores {"name": "..."} as 12 bytes of frame plus the value
        for size, ok in ((1023, True), (1024, True), (1025, False)):
            meta = json.dumps({"name": "x" * (size - 12)})
            if ok:
                self.insert(world, meta)
                stored = world["conn"].execute(
                    "select max(octet_length(meta::text)) from audit_log where meta is not null"
                ).fetchone()[0]
                assert stored >= size
            else:
                with pytest.raises(psycopg.errors.CheckViolation):
                    self.insert(world, meta)

    @pytest.mark.parametrize(
        ("what", "meta"),
        [
            ("an array", "[1,2]"),
            ("a number", "7"),
            ("a string", '"text"'),
            ("an object over 1 KB", json.dumps({"name": "x" * 1100})),
        ],
        ids=["an_array", "a_number", "a_string", "an_object_over_1_kb"],
    )
    def test_refuses(self, world, what, meta):
        with pytest.raises(psycopg.errors.CheckViolation) as err:
            self.insert(world, meta)
        assert err.value.sqlstate == "23514"
        assert err.value.diag.constraint_name == "audit_log_meta_small"


class TestSessionsUserAgent:
    @staticmethod
    def insert(world, agent: str):
        return world["conn"].execute(
            """insert into sessions (id, user_id, expires_at, user_agent)
               values (%s, %s, now() + interval '1 day', %s)""",
            (f"agent-{len(agent.encode('utf-16-le')) // 2}", world["user_id"], agent)  # JS length: UTF-16 units,
        )

    def test_takes_up_to_200_characters_counted_as_characters(self, world):
        self.insert(world, "a" * 200)
        self.insert(world, "\U0001F600" * 200)

    def test_refuses_201(self, world):
        with pytest.raises(psycopg.errors.CheckViolation) as err:
            self.insert(world, "a" * 201)
        assert err.value.sqlstate == "23514"
        assert err.value.diag.constraint_name == "sessions_user_agent_len"
