"""Unit half of node-reference:server/test/admin-audit-export.test.ts (5 of 16 cases; the 11 route cases are in
tests/blackbox/test_admin_audit_export_route.py). White-box: qbase_server.audit.export (module not built yet).

Contract chosen: csv_cell(value: str | None) -> str (None is an empty cell; Node's undefined has no Python twin) and
`await export_activity_csv(db, filters: dict, max_rows: int) -> result` with `.rows` (int) and `.truncated` (bool);
filters use the query names (userId, saves). `create_db(url)` has `await close()`.
"""

from __future__ import annotations

import asyncio
import uuid

import psycopg

from helpers import Session, impl


def export():
    return impl("qbase_server.audit.export")


class TestCsvCell:
    def test_leaves_a_plain_value_alone_and_an_empty_one_empty(self):
        assert export().csv_cell("diagram.publish") == "diagram.publish"
        assert export().csv_cell("") == ""
        assert export().csv_cell(None) == ""

    def test_quotes_a_value_with_a_comma_a_quote_or_a_line_break(self):
        assert export().csv_cell("a,b") == '"a,b"'
        assert export().csv_cell('say "hi"') == '"say ""hi"""'
        assert export().csv_cell("two\nlines") == '"two\nlines"'
        assert export().csv_cell("two\r\nlines") == '"two\r\nlines"'

    def test_keeps_non_latin_text_as_it_is(self):
        assert export().csv_cell("ბაზა ორდერები") == "ბაზა ორდერები"

    def test_stops_a_spreadsheet_from_running_a_title_as_a_formula(self):
        for bad in ["=1+1", "+SUM(A1)", "-2+3", "@cmd", "\tx", "\rx"]:
            cell = export().csv_cell(bad)
            assert cell.removeprefix('"').startswith("'"), bad
        assert export().csv_cell('=HYPERLINK("http://x","y")') == '"\'=HYPERLINK(""http://x"",""y"")"'
        # a dash or equals sign later in the value is harmless
        assert export().csv_cell("a-b=c") == "a-b=c"


def test_stops_at_the_most_rows_one_file_holds_and_says_so(session: Session, database_url):
    actor = str(uuid.uuid4())
    mod, db_client = export(), impl("qbase_server.db.client")
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("insert into users (id, email, password_hash) values (%s::uuid, 'cap@example.com', 'x')", (actor,))
        conn.execute(
            "insert into audit_log (user_id, action, at) select %s::uuid, 'user.sign_in', "
            "'2035-01-01T00:00:00Z'::timestamptz + (g * interval '1 second') from generate_series(1, 12) g",
            (actor,),
        )

    async def go():
        db = db_client.create_db(database_url)
        try:
            capped = await mod.export_activity_csv(db, {"userId": actor, "saves": "show"}, 5)
            assert capped.rows == 5
            assert capped.truncated is True
            # exactly the limit is not truncated
            exact = await mod.export_activity_csv(db, {"userId": actor, "saves": "show"}, 12)
            assert exact.rows == 12
            assert exact.truncated is False
        finally:
            await db.close()

    asyncio.run(go())
