"""Port of node-reference:server/test/model-indexes.test.ts (14 cases: 13 parametrized rows and the duplicate-index check), SQL only.

Each index exists for a named query (see the comments in node-reference:server/src/db/schema.ts). This asks the planner, with
sequential scans switched off, whether it can use the index for that query. It guards the shape of an index (column
order, DESC and NULLS FIRST) against drifting away from the query it serves; how fast the query is on real data is
measured separately with EXPLAIN (ANALYZE, BUFFERS).

The schema comes from the target's migrations, so `module_session` starts the target (and so migrates the database)
before the module-scoped connection is used. Node's `TEST_URL` is the `database_url` fixture.
"""

from __future__ import annotations

import psycopg
import pytest

from helpers import Session

ID = "00000000-0000-0000-0000-000000000001"
WHEN = "2026-01-01T00:00:00Z"

CASES = [
    (
        "GET /admin/audit, no filter (also the keyset order)",
        """select id, at, action, user_id, diagram_id from audit_log
              order by at desc, id desc limit 20""",
        "audit_log_at_id_idx",
    ),
    (
        "retention delete: audit rows older than the cutoff",
        f"delete from audit_log where at < '{WHEN}'",
        "audit_log_at_id_idx",
    ),
    (
        "GET /admin/audit?action=",
        """select id from audit_log where action = 'diagram.publish'
              order by at desc, id desc limit 20""",
        "audit_log_action_at_idx",
    ),
    (
        "GET /admin/audit?userId=",
        f"""select id from audit_log where user_id = '{ID}'
              order by at desc, id desc limit 20""",
        "audit_log_user_at_idx",
    ),
    (
        "GET /admin/audit?diagramId=",
        f"""select id from audit_log where diagram_id = '{ID}'
              order by at desc, id desc limit 20""",
        "audit_log_diagram_at_idx",
    ),
    (
        "a project’s diagrams, newest first (workspace list)",
        f"""select id, title, updated_at from diagrams
              where project_id = '{ID}' order by updated_at desc""",
        "diagrams_project_idx",
    ),
    (
        "admin project list: diagrams in a project",
        f"select count(*) from diagrams where project_id = '{ID}'",
        "diagrams_project_idx",
    ),
    (
        "admin delete user: hand the diagrams to the admin",
        f"update diagrams set owner_id = '{ID}' where owner_id = '{ID}'",
        "diagrams_owner_idx",
    ),
    (
        "sign-in, sign-out, password reset: delete a user’s sessions",
        f"delete from sessions where user_id = '{ID}'",
        "sessions_user_idx",
    ),
    (
        "GET /diagrams/:id/share-links",
        f"""select * from share_links where diagram_id = '{ID}'
              order by created_at desc""",
        "share_links_diagram_idx",
    ),
    (
        "deleting a user: clear who published their snapshots",
        f"update snapshots set published_by = null where published_by = '{ID}'",
        "snapshots_published_by_idx",
    ),
    (
        "a diagram’s published versions (existing index, kept)",
        f"""select version from snapshots where diagram_id = '{ID}'
              order by version desc""",
        "snapshots_diagram_version_idx",
    ),
    (
        "sign-in: look a user up by email",
        "select id from users where lower(email) = lower('a@example.com')",
        "users_email_lower_idx",
    ),
]


@pytest.fixture(scope="module")
def client(module_session: Session, database_url: str):
    with psycopg.connect(database_url, autocommit=True) as conn:
        # The planner picks between two indexes for "this action, newest first"
        # by how common the action is, so the answer must not depend on what an
        # earlier test file left in the table. Give it a log shaped like a real
        # one: mostly saves, a publish now and then.
        conn.execute("truncate table audit_log restart identity")
        conn.execute(
            """insert into audit_log (user_id, action, at)
             select gen_random_uuid(),
                    case when g % 100 = 0 then 'diagram.publish' else 'diagram.update' end,
                    now() - (g || ' seconds')::interval
               from generate_series(1, 3000) g"""
        )
        conn.execute("analyze audit_log")
        # a tiny table is read with a sequential scan; ask for an index if one can serve
        conn.execute("set enable_seqscan = off")
        try:
            yield conn
        finally:
            conn.execute("truncate table audit_log restart identity")


class TestIndexesServeTheQueriesTheyWereMadeFor:
    """describe('indexes serve the queries they were made for')"""

    @pytest.mark.parametrize(("query", "sql", "index"), CASES, ids=[c[0] for c in CASES])
    def test_query(self, client, query, sql, index):
        rows = client.execute(f"explain {sql}").fetchall()
        plan = "\n".join(r[0] for r in rows)
        assert index in plan

    def test_has_no_index_that_repeats_another_one_on_the_same_leading_columns(self, client):
        rows = client.execute(
            r"""select tablename, indexname,
                    regexp_replace(indexdef, '^.*USING btree \((.*)\)$', '\1') as columns
               from pg_indexes
              where schemaname = 'public' and indexdef like '%USING btree%'
                and indexdef not like '%WHERE%'"""
        ).fetchall()
        clashes: list[str] = []
        for a_table, a_name, a_cols in rows:
            for b_table, b_name, b_cols in rows:
                if a_name >= b_name or a_table != b_table:
                    continue
                (short_name, short_cols), (long_name, long_cols) = (
                    ((a_name, a_cols), (b_name, b_cols))
                    if len(a_cols) <= len(b_cols)
                    else ((b_name, b_cols), (a_name, a_cols))
                )
                if long_cols == short_cols or long_cols.startswith(f"{short_cols},"):
                    clashes.append(f"{short_name} repeats {long_name}")
        assert clashes == []
