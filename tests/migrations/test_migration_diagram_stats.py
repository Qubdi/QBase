"""Port of node-reference:server/test/migration-diagram-stats.test.ts (3 cases): migration 0022 (diagram stats) run against a database
that already holds diagrams, in its own throwaway database. SQL only (see migration_helpers.py).
"""

from __future__ import annotations

import json

import psycopg
import pytest

from migration_helpers import apply_before, apply_through, drop_database, fresh_database, url_for

MIGRATION = "0022_diagram_stats"
DATABASE = "qbase_mig_diagram_stats"


@pytest.fixture(scope="module")
def world():
    fresh_database(DATABASE)
    with psycopg.connect(url_for(DATABASE), autocommit=True) as conn:
        apply_before(conn, MIGRATION)
        user_id = conn.execute(
            "insert into users (email, password_hash) values ('a@example.com', 'x') returning id"
        ).fetchone()[0]
        project_id = conn.execute("insert into projects (name, slug) values ('P', 'p') returning id").fetchone()[0]

        def insert(title: str, content) -> str:
            return conn.execute(
                """insert into diagrams (owner_id, project_id, title, content)
                   values (%s, %s, %s, %s::jsonb) returning id""",
                (user_id, project_id, title, json.dumps(content)),
            ).fetchone()[0]

        ids = {
            "full": insert(
                "Full",
                {
                    "databaseType": "postgresql",
                    "databaseEdition": "enterprise",
                    "tables": [{}, {}, {}],
                    "relationships": [{}],
                    "createdAt": "2026-01-01T00:00:00.000Z",
                },
            ),
            "empty": insert("Empty", {}),
            # content the editor never wrote: counts must not fail or invent numbers
            "odd": insert("Odd", {"databaseType": "", "tables": "not a list", "relationships": None}),
        }
        apply_through(conn, MIGRATION)
        yield {"conn": conn, **ids}
    drop_database(DATABASE)


def stats(conn, diagram_id) -> dict:
    row = conn.execute(
        """select stat_database_type, stat_database_edition, stat_table_count, stat_relationship_count, stat_created_at
             from diagrams where id = %s""",
        (diagram_id,),
    ).fetchone()
    return dict(zip(["databaseType", "databaseEdition", "tableCount", "relationshipCount", "createdAt"], row, strict=True))


def test_fills_in_the_numbers_of_diagrams_that_already_exist(world):
    assert stats(world["conn"], world["full"]) == {
        "databaseType": "postgresql",
        "databaseEdition": "enterprise",
        "tableCount": 3,
        "relationshipCount": 1,
        "createdAt": "2026-01-01T00:00:00.000Z",
    }


def test_counts_nothing_for_a_diagram_with_no_tables_and_reads_blanks_as_missing(world):
    none = {"databaseType": None, "databaseEdition": None, "tableCount": 0, "relationshipCount": 0, "createdAt": None}
    assert stats(world["conn"], world["empty"]) == none
    assert stats(world["conn"], world["odd"]) == none


def test_keeps_the_numbers_current_when_the_content_is_saved(world):
    conn = world["conn"]
    conn.execute(
        "update diagrams set content = %s::jsonb where id = %s",
        (json.dumps({"tables": [{}, {}], "databaseType": "mysql"}), world["empty"]),
    )
    got = stats(conn, world["empty"])
    assert got["tableCount"] == 2
    assert got["databaseType"] == "mysql"
    # the columns the new content does not name are blank, not left from before
    assert got["databaseEdition"] is None
    assert got["relationshipCount"] == 0
    assert got["createdAt"] is None
