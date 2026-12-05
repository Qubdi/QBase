"""Route half of node-reference:server/test/admin-audit-export.test.ts (11 of 16 cases; csvCell and the row cap, 5 cases, are in
tests/unit/test_admin_audit_export_unit.py). Black-box: GET /admin/audit/export.

Rows for a made-up actor are inserted by SQL, as Node did with drizzle.
"""

from __future__ import annotations

import re
import uuid

import psycopg
import pytest

from helpers import Session, TestUser

BOM = "\ufeff"
HEADER = "time_utc,who,action,diagram,project,target_user,details\r\n"


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = type("W", (), {})()
    w.s = s
    w.admin = s.register_user("admin@example.com")
    w.member = s.register_user("member@example.com")
    w.conn = psycopg.connect(database_url, autocommit=True)
    yield w
    w.conn.close()


def get(w, user: TestUser | None, query: str = ""):
    return w.s.client.get(f"/admin/audit/export{query}", headers=user.headers if user else {})


def insert_as(w, user_id: str, rows: list[dict]) -> None:
    for r in rows:
        meta = None if r.get("meta") is None else __import__("json").dumps(r["meta"])
        w.conn.execute(
            "insert into audit_log (user_id, action, at, meta) values (%s::uuid, %s, %s::timestamptz, %s::jsonb)",
            (user_id, r["action"], r["at"], meta),
        )


def make_user(w, email: str) -> str:
    actor = str(uuid.uuid4())
    w.conn.execute("insert into users (id, email, password_hash) values (%s::uuid, %s, 'x')", (actor, email))
    return actor


def lines(csv: str) -> list[str]:
    return [l for l in csv.replace(BOM, "").split("\r\n") if l != ""]


def exports_count(w) -> int:
    res = w.s.client.get("/admin/audit?group=exports", headers=w.admin.headers)
    return len(res.json()["items"])


class TestGetAdminAuditExport:
    def test_is_for_admins_only(self, w):
        assert get(w, None).status_code == 401
        assert get(w, w.member).status_code == 404

    def test_sends_a_csv_file_with_a_header_row_and_a_byte_order_mark(self, w):
        res = get(w, w.admin)
        assert res.status_code == 200
        assert res.headers["content-type"] == "text/csv; charset=utf-8"
        assert re.fullmatch(
            r'attachment; filename="qbase-activity-\d{4}-\d{2}-\d{2}\.csv"', res.headers["content-disposition"]
        )
        assert res.headers["cache-control"] == "no-store"
        assert res.text.startswith(BOM + HEADER)

    def test_lists_newest_first_with_who_what_and_when(self, w):
        actor = make_user(w, "actor@example.com")
        insert_as(w, actor, [
            {"action": "project.create", "at": "2031-01-01T10:00:00Z", "meta": {"name": "Orders"}},
            {"action": "diagram.publish", "at": "2031-01-02T10:00:00Z", "meta": {"version": 3}},
        ])
        res = get(w, w.admin, f"?userId={actor}")
        rows = lines(res.text)
        assert len(rows) == 3
        assert rows[1] == '2031-01-02T10:00:00.000Z,actor@example.com,diagram.publish,,,,"{""version"":3}"'
        assert "2031-01-01T10:00:00.000Z,actor@example.com,project.create" in rows[2]
        assert res.headers["x-row-count"] == "2"
        assert res.headers["x-truncated"] == "false"

    def test_applies_the_same_filters_as_the_list_group_date_range_and_saves(self, w):
        actor = make_user(w, "filter@example.com")
        insert_as(w, actor, [
            {"action": "diagram.update", "at": "2032-03-01T09:00:00Z"},
            {"action": "diagram.publish", "at": "2032-03-01T10:00:00Z"},
            {"action": "share.create", "at": "2032-03-02T10:00:00Z"},
            {"action": "share.revoke", "at": "2032-04-01T10:00:00Z"},
        ])

        def actions(query: str) -> list[str]:
            return [l.split(",")[2] for l in lines(get(w, w.admin, f"?userId={actor}&{query}").text)[1:]]

        assert actions("") == ["share.revoke", "share.create", "diagram.publish", "diagram.update"]
        assert actions("saves=hide") == ["share.revoke", "share.create", "diagram.publish"]
        assert actions("group=sharing") == ["share.revoke", "share.create"]
        assert actions("from=2032-03-02T00:00:00Z&to=2032-03-31T00:00:00Z") == ["share.create"]

    def test_names_the_diagram_and_the_project_and_quotes_a_title_that_needs_it(self, w):
        diagram_id = w.s.create_diagram(w.admin, 'Orders, "v2"')
        res = get(w, w.admin, f"?diagramId={diagram_id}")
        assert len(lines(res.text)) >= 2
        assert '"Orders, ""v2"""' in res.text

    def test_does_not_let_a_diagram_title_run_as_a_formula_in_a_spreadsheet(self, w):
        diagram_id = w.s.create_diagram(w.admin, '=HYPERLINK("http://evil.example","open")')
        res = get(w, w.admin, f"?diagramId={diagram_id}")
        assert '"\'=HYPERLINK(""http://evil.example"",""open"")"' in res.text
        # no cell begins with the equals sign
        for line in lines(res.text):
            assert not re.search(r"(^|,)=", line)
            assert not re.search(r'(^|,)"=', line)

    def test_keeps_a_deleted_account_out_of_the_who_column_but_not_out_of_the_file(self, w):
        gone = str(uuid.uuid4())
        insert_as(w, gone, [{"action": "user.sign_in", "at": "2033-01-01T00:00:00Z"}])
        res = get(w, w.admin, f"?userId={gone}")
        assert lines(res.text)[1] == "2033-01-01T00:00:00.000Z,,user.sign_in,,,,"

    def test_walks_past_the_page_size_without_skipping_or_repeating_a_row(self, w):
        actor = make_user(w, "many@example.com")
        w.conn.execute(
            "insert into audit_log (user_id, action, at) select %s::uuid, 'user.sign_in', "
            "'2034-01-01T00:00:00Z'::timestamptz + (g * interval '1 second') from generate_series(1, 1201) g",
            (actor,),
        )
        res = get(w, w.admin, f"?userId={actor}")
        rows = lines(res.text)[1:]
        assert len(rows) == 1201
        times = [r.split(",")[0] for r in rows]
        assert len(set(times)) == 1201
        # newest first
        assert sorted(times, reverse=True) == times
        assert res.headers["x-row-count"] == "1201"

    def test_refuses_a_filter_it_does_not_know(self, w):
        assert get(w, w.admin, "?group=nonsense").status_code == 400
        assert get(w, w.admin, "?userId=not-a-uuid").status_code == 400

    def test_records_that_an_admin_took_a_copy_with_how_many_rows(self, w):
        before = w.s.client.get("/admin/audit?group=exports", headers=w.admin.headers).json()
        res = get(w, w.admin, "?saves=hide")
        rows = int(res.headers["x-row-count"])
        after = w.s.client.get("/admin/audit?group=exports", headers=w.admin.headers).json()
        assert len(after["items"]) == len(before["items"]) + 1
        top = after["items"][0]
        assert top["action"] == "audit.export"
        assert top["userEmail"] == "admin@example.com"
        assert top["meta"] == {"rows": rows, "filters": {"saves": "hide"}}

    def test_keeps_people_who_are_not_admins_from_taking_a_copy_and_writes_nothing_for_them(self, w):
        before = exports_count(w)
        get(w, w.member)
        assert exports_count(w) == before
