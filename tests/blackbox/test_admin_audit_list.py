"""Route half of node-reference:server/test/admin-audit.test.ts (18 of 23 cases; the group and cursor-codec cases, 5, are in
tests/unit/test_admin_audit_units.py). Black-box: GET /admin/audit.

Node's ACTIVITY_MAX_LIMIT is a literal here (100, from audit/activity.ts). Per the manifest: user.create no longer
exists, the target-name case uses user.delete, and the created-as-admin case is dropped.
"""

from __future__ import annotations

import base64
import json
import uuid

import psycopg
import pytest

from helpers import Session, TestUser

ACTIVITY_MAX_LIMIT = 100


@pytest.fixture(scope="module")
def w(module_session: Session, database_url: str):
    s = module_session
    w = type("W", (), {})()
    w.s = s
    # the first account is the admin
    w.admin = s.register_user("admin@example.com")
    w.member = s.register_user("member@example.com")
    w.diagram_id = s.create_diagram(w.admin)
    w.conn = psycopg.connect(database_url, autocommit=True)
    yield w
    w.conn.close()


def lst(w, user: TestUser | None, query: str = ""):
    return w.s.client.get(f"/admin/audit{query}", headers=user.headers if user else {})


def page(w, query: str = "") -> dict:
    res = lst(w, w.admin, query)
    assert res.status_code == 200
    return res.json()


def call(w, method: str, url: str, payload=None):
    kw = {"json": payload} if payload is not None else {}
    return w.s.client.request(method, url, headers=w.admin.headers, **kw)


def insert_as(w, user_id: str, rows: list[dict]) -> None:
    for r in rows:
        meta = None if r.get("meta") is None else json.dumps(r["meta"])
        w.conn.execute(
            "insert into audit_log (user_id, action, at, meta) values (%s::uuid, %s, %s::timestamptz, %s::jsonb)",
            (user_id, r["action"], r["at"], meta),
        )


def test_requires_login_and_hides_itself_from_non_admins(w):
    assert lst(w, None).status_code == 401
    assert lst(w, w.member).status_code == 404


def test_lists_newest_first_with_the_actor_email(w):
    items = page(w)["items"]
    assert len(items) > 0
    # the same instants as Date.parse: ISO strings with milliseconds sort the same as the times
    ats = [r["at"] for r in items]
    assert sorted(ats, reverse=True) == ats
    assert any(r["action"] == "diagram.create" and r["userEmail"] == "admin@example.com" for r in items)


class TestFilters:
    def test_by_action(self, w):
        items = page(w, "?action=diagram.create")["items"]
        assert len(items) > 0
        assert all(r["action"] == "diagram.create" for r in items)

    def test_by_diagram(self, w):
        items = page(w, f"?diagramId={w.diagram_id}")["items"]
        assert len(items) > 0
        assert all(r["diagramId"] == w.diagram_id for r in items)

    def test_by_actor(self, w):
        items = page(w, f"?userId={w.admin.id}")["items"]
        assert len(items) > 0
        assert all(r["userId"] == w.admin.id for r in items)
        # someone who did nothing has no rows (signing in is itself logged)
        assert page(w, f"?userId={uuid.uuid4()}")["items"] == []
        theirs = page(w, f"?userId={w.member.id}")["items"]
        assert all(r["userId"] == w.member.id for r in theirs)

    def test_by_group_only_that_kind_of_action(self, w):
        def in_group(group: str):
            return page(w, f"?group={group}&limit=100")["items"]

        users = in_group("users")
        assert len(users) > 0
        assert all(r["action"].startswith("user.") for r in users)
        projects = in_group("projects")
        assert len(projects) > 0
        assert all(r["action"].startswith(("project.", "connection.")) for r in projects)
        assert lst(w, w.admin, "?group=nonsense").status_code == 400

    def test_by_date_range_both_ends_included(self, w):
        actor = str(uuid.uuid4())
        insert_as(w, actor, [
            {"action": "diagram.publish", "at": "2020-03-01T10:00:00Z"},
            {"action": "diagram.publish", "at": "2020-03-02T10:00:00Z"},
            {"action": "diagram.publish", "at": "2020-03-03T10:00:00Z"},
        ])

        def days(query: str) -> list[str]:
            return [r["at"][:10] for r in page(w, f"?userId={actor}{query}")["items"]]

        assert days("") == ["2020-03-03", "2020-03-02", "2020-03-01"]
        assert days("&from=2020-03-02T10:00:00Z&to=2020-03-03T10:00:00Z") == ["2020-03-03", "2020-03-02"]
        assert days("&to=2020-03-01T23:59:59Z") == ["2020-03-01"]
        assert days("&from=2021-01-01") == []

    def test_can_leave_out_saves_the_most_frequent_action(self, w):
        actor = str(uuid.uuid4())
        insert_as(w, actor, [
            {"action": "diagram.update", "at": "2020-04-01T10:00:00Z"},
            {"action": "diagram.publish", "at": "2020-04-01T10:01:00Z"},
            {"action": "diagram.update", "at": "2020-04-01T10:02:00Z"},
        ])

        def actions(query: str) -> list[str]:
            return [r["action"] for r in page(w, f"?userId={actor}{query}")["items"]]

        assert len(actions("")) == 3
        assert len(actions("&saves=show")) == 3
        assert actions("&saves=hide") == ["diagram.publish"]

    def test_rejects_a_malformed_filter(self, w):
        assert lst(w, w.admin, "?userId=nope").status_code == 400
        assert lst(w, w.admin, "?from=yesterday").status_code == 400
        assert lst(w, w.admin, "?saves=maybe").status_code == 400


class TestCursorPaging:
    def test_visits_every_row_once_newest_first_across_ties_and_microseconds(self, w):
        actor = str(uuid.uuid4())
        # equal times (ordered by id), times that differ by microseconds inside one millisecond, a later and an
        # earlier one
        times = [
            "2021-06-01T12:00:00.500000Z",
            "2021-06-01T12:00:00.500000Z",
            "2021-06-01T12:00:00.500000Z",
            "2021-06-01T12:00:00.123456Z",
            "2021-06-01T12:00:00.123100Z",
            "2021-06-01T12:00:00.123900Z",
            "2021-06-01T12:00:00.123456Z",
            "2021-06-01T12:00:01.000000Z",
            "2021-06-01T11:59:59.999999Z",
        ]
        insert_as(w, actor, [{"action": "diagram.publish", "at": at} for at in times])
        expected = [
            int(r[0])
            for r in w.conn.execute(
                "select id from audit_log where user_id = %s::uuid order by at desc, id desc", (actor,)
            ).fetchall()
        ]
        assert len(expected) == len(times)

        for size in [1, 2, 4, 9, 20]:
            seen: list[int] = []
            cursor = None
            for _ in range(20):
                nxt = page(w, f"?userId={actor}&limit={size}" + (f"&cursor={cursor}" if cursor else ""))
                assert len(nxt["items"]) <= size
                seen += [r["id"] for r in nxt["items"]]
                cursor = nxt["nextCursor"]
                if not cursor:
                    break
                # a page that is not the last one is full
                assert len(nxt["items"]) == size
            assert seen == expected, f"page size {size}"

    def test_gives_no_cursor_when_everything_fits_on_one_page(self, w):
        actor = str(uuid.uuid4())
        insert_as(w, actor, [
            {"action": "diagram.publish", "at": "2022-01-01T00:00:00Z"},
            {"action": "diagram.publish", "at": "2022-01-02T00:00:00Z"},
        ])
        assert page(w, f"?userId={actor}&limit=2")["nextCursor"] is None
        assert isinstance(page(w, f"?userId={actor}&limit=1")["nextCursor"], str)

    def test_keeps_filtering_when_a_cursor_is_passed_on(self, w):
        actor = str(uuid.uuid4())
        insert_as(w, actor, [
            {"action": "diagram.publish", "at": "2023-01-01T00:00:00Z"},
            {"action": "share.create", "at": "2023-01-02T00:00:00Z"},
            {"action": "diagram.publish", "at": "2023-01-03T00:00:00Z"},
            {"action": "share.create", "at": "2023-01-04T00:00:00Z"},
            {"action": "diagram.publish", "at": "2023-01-05T00:00:00Z"},
        ])
        first = page(w, f"?userId={actor}&group=diagrams&limit=2")
        second = page(w, f"?userId={actor}&group=diagrams&limit=2&cursor={first['nextCursor']}")
        assert [r["at"][:10] for r in first["items"] + second["items"]] == ["2023-01-05", "2023-01-03", "2023-01-01"]
        assert second["nextCursor"] is None

    def test_refuses_a_made_up_cursor_and_a_limit_that_is_too_large(self, w):
        assert lst(w, w.admin, "?cursor=hello").status_code == 400
        wrong = base64.urlsafe_b64encode(b"2021-06-01T12:00:00.000000Z|1; select 1").rstrip(b"=").decode()
        assert lst(w, w.admin, f"?cursor={wrong}").status_code == 400
        assert lst(w, w.admin, "?limit=0").status_code == 400
        assert lst(w, w.admin, f"?limit={ACTIVITY_MAX_LIMIT + 1}").status_code == 400
        assert lst(w, w.admin, f"?limit={ACTIVITY_MAX_LIMIT}").status_code == 200


class TestTheNamesBehindTheIds:
    def test_shows_names_that_exist_and_the_recorded_name_once_they_are_gone(self, w):
        created = call(w, "POST", "/admin/projects", {"name": "Billing"})
        project_id = created.json()["id"]
        titled = w.s.create_diagram(w.admin, "Orders")

        def latest(action: str) -> dict:
            return page(w, f"?action={action}&limit=1")["items"][0]

        # while they exist, the current name wins
        call(w, "PATCH", f"/admin/projects/{project_id}", {"name": "Invoicing"})
        made = latest("project.create")
        assert made["projectId"] == project_id
        assert made["projectName"] == "Invoicing"
        diagram_row = latest("diagram.create")
        assert diagram_row["diagramId"] == titled
        assert diagram_row["diagramTitle"] == "Orders"

        # once they are gone, what the row recorded
        call(w, "DELETE", f"/diagrams/{titled}")
        call(w, "DELETE", f"/admin/projects/{project_id}", {"adminPassword": "Password-123!"})
        after_create = latest("project.create")
        assert after_create["projectId"] == project_id
        assert after_create["projectName"] == "Billing"  # as it was named then
        after_delete = latest("project.delete")
        assert after_delete["projectId"] == project_id
        assert after_delete["projectName"] == "Invoicing"
        assert latest("diagram.delete")["diagramTitle"] == "Orders"
        # and the rows made before the deletion still say who and what
        items = page(w, f"?diagramId={titled}&limit=100")["items"]
        assert len(items) >= 2
        assert all(r["diagramTitle"] == "Orders" for r in items)

    def test_names_the_person_an_admin_acted_on_and_keeps_the_row_when_they_are_deleted(self, w):
        target = w.s.register_user("target@example.com")
        call(w, "DELETE", f"/admin/users/{target.id}")
        row = page(w, "?action=user.delete&limit=1")["items"][0]
        assert row["targetUserId"] == target.id
        # the account is gone, so its address is too; the row stays
        assert row["targetUserEmail"] is None
        assert row["userEmail"] == "admin@example.com"

    def test_has_no_email_for_an_actor_whose_account_is_gone(self, w):
        ghost = str(uuid.uuid4())
        insert_as(w, ghost, [{"action": "diagram.publish", "at": "2024-01-01T00:00:00Z"}])
        row = page(w, f"?userId={ghost}")["items"][0]
        assert row["userId"] == ghost
        assert row["userEmail"] is None

    def test_does_not_take_a_project_name_for_a_diagram_title_or_the_reverse(self, w):
        actor = str(uuid.uuid4())
        insert_as(w, actor, [
            {"action": "project.delete", "at": "2024-02-01T00:00:00Z",
             "meta": {"projectId": str(uuid.uuid4()), "name": "Old project"}},
            {"action": "diagram.delete", "at": "2024-02-02T00:00:00Z",
             "meta": {"projectId": str(uuid.uuid4()), "name": "Old diagram"}},
        ])
        diagram, project = page(w, f"?userId={actor}")["items"]
        assert diagram["diagramTitle"] == "Old diagram"
        assert diagram["projectName"] is None
        assert project["projectName"] == "Old project"
        assert project["diagramTitle"] is None

    def test_still_answers_when_meta_holds_a_value_that_is_not_an_id(self, w):
        actor = str(uuid.uuid4())
        insert_as(w, actor, [
            {"action": "project.member_set", "at": "2024-03-01T00:00:00Z",
             "meta": {"projectId": "not-a-uuid", "targetUserId": "42"}},
        ])
        res = lst(w, w.admin, f"?userId={actor}")
        assert res.status_code == 200
        row = res.json()["items"][0]
        assert row["projectName"] is None
        assert row["targetUserEmail"] is None
