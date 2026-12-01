"""Port of node-reference:server/test/list-caps.test.ts (2 cases). Black-box.

Node imports MAX_UNPAGED_ROWS from lib/limits; here it is a literal (5000, the value in node-reference:server/src/lib/limits.ts).
"""

from __future__ import annotations

import pytest

from helpers import Session, TestUser

MAX_UNPAGED_ROWS = 5000


class Ctx:
    s: Session
    admin: TestUser
    diagram_id: str
    project_id: str


@pytest.fixture(scope="module")
def ctx(module_session: Session, database_url: str) -> Ctx:
    import psycopg

    c = Ctx()
    s = c.s = module_session
    c.admin = s.register_user("admin@example.com")
    c.diagram_id = s.create_diagram(c.admin, "Big team")
    with psycopg.connect(database_url, autocommit=True) as db:
        row = db.execute("select project_id from diagrams where id = %s", (c.diagram_id,)).fetchone()
        c.project_id = str(row[0])
        # one statement makes more members than the cap
        db.execute(
            "insert into users (email, password_hash) "
            "select 'member' || i || '@example.com', 'x' from generate_series(1, %s) i",
            (MAX_UNPAGED_ROWS + 1,),
        )
        db.execute(
            "insert into project_members (project_id, user_id, role) "
            "select %s::uuid, id, 'viewer' from users where email like 'member%%@example.com'",
            (c.project_id,),
        )
    return c


class TestListsThatAreNotPagedStopAtACap:
    """describe('lists that are not paged stop at a cap')"""

    def test_cuts_the_diagram_members_list_at_the_cap_in_email_order(self, ctx):
        res = ctx.s.client.get(f"/diagrams/{ctx.diagram_id}/members", headers=ctx.admin.headers)
        assert res.status_code == 200
        rows = res.json()
        assert len(rows) == MAX_UNPAGED_ROWS
        emails = [r["email"] for r in rows]
        # Node compares with < and >, that is by code point
        assert emails == sorted(emails)

    def test_cuts_the_admin_project_members_list_at_the_cap(self, ctx):
        res = ctx.s.client.get(f"/admin/projects/{ctx.project_id}/members", headers=ctx.admin.headers)
        assert res.status_code == 200
        assert len(res.json()) == MAX_UNPAGED_ROWS
