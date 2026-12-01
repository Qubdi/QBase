"""Port of node-reference:server/test/migration-drop-comments.test.ts (4 cases): migration 0018 (drop the comments table and its enum)
run against a database that holds comments, diagrams and audit rows. Own throwaway database; stops after 0018.
SQL only (see migration_helpers.py).
"""

from __future__ import annotations

import psycopg
import pytest

from migration_helpers import apply_before, apply_through, drop_database, fresh_database, url_for

MIGRATION = "0018_drop_comments"
DATABASE = "qbase_mig_drop_comments"


def exists(conn, sql: str, *params) -> bool:
    return conn.execute(sql, params).fetchone() is not None


@pytest.fixture(scope="module")
def conn():
    fresh_database(DATABASE)
    with psycopg.connect(url_for(DATABASE), autocommit=True) as conn:
        apply_before(conn, MIGRATION)
        # a diagram with two comments on it, and audit rows about comments
        user = conn.execute("insert into users (email, password_hash) values ('a@example.com', 'x') returning id").fetchone()[0]
        project = conn.execute("insert into projects (name, slug) values ('P', 'p') returning id").fetchone()[0]
        diagram = conn.execute(
            """insert into diagrams (owner_id, project_id, title, content)
               values (%s, %s, 'Orders', '{}'::jsonb) returning id""",
            (user, project),
        ).fetchone()[0]
        conn.execute(
            """insert into comments (diagram_id, target_type, target_id, body, author_id)
               values (%s, 'table', 't1', 'first', %s), (%s, 'field', 'f1', 'second', %s)""",
            (diagram, user, diagram, user),
        )
        conn.execute(
            """insert into audit_log (user_id, action, diagram_id)
               values (%s, 'comment.create', %s), (%s, 'diagram.publish', %s)""",
            (user, diagram, user, diagram),
        )
        assert exists(conn, "select 1 from comments")
        apply_through(conn, MIGRATION)
        yield conn
    drop_database(DATABASE)


def test_removes_the_comments_table_and_its_enum(conn):
    assert not exists(
        conn, "select 1 from information_schema.tables where table_schema = 'public' and table_name = 'comments'"
    )
    assert not exists(conn, "select 1 from pg_type where typname = 'comment_target'")


def test_leaves_the_diagram_it_belonged_to_and_everything_else_alone(conn):
    assert conn.execute("select title from diagrams").fetchall() == [("Orders",)]
    assert conn.execute("select count(*)::int from users").fetchone()[0] == 1


def test_keeps_the_audit_rows_including_the_ones_about_comments_history_is_not_rewritten(conn):
    rows = conn.execute("select action from audit_log order by id").fetchall()
    assert [r[0] for r in rows] == ["comment.create", "diagram.publish"]


def test_leaves_the_other_enums(conn):
    for name in ["share_access", "drift_status"]:
        assert exists(conn, "select 1 from pg_type where typname = %s", name)
