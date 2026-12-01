"""Port of node-reference:server/test/lists.test.ts (26 cases): paged and searchable lists. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks.
"""

from __future__ import annotations

import pytest

from helpers import Session, TestUser


class Ctx:
    admin: TestUser
    member: TestUser
    stranger: TestUser
    project_ids: dict[str, str]
    s: Session

    def get(self, url: str, who: TestUser | None = None):
        return self.s.client.get(url, headers=who.headers if who else None)


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.admin = s.register_user("admin@example.com")
    c.member = s.register_user("member@example.com")
    c.stranger = s.register_user("stranger@example.com")
    for n in ["ann", "bob", "cara", "dave", "eve"]:
        s.register_user(f"{n}@corp.example.com")
    s.register_user("under_score@sale.example.com")

    c.project_ids = {}
    for name in ["Alpha", "Beta Billing", "Gamma", "Delta", "Epsilon", "Zeta 100%"]:
        res = s.client.post("/admin/projects", headers=c.admin.headers, json={"name": name})
        c.project_ids[name] = res.json()["id"]

    def put_member(project_id: str, user_id: str, role: str) -> None:
        s.client.put(f"/admin/projects/{project_id}/members/{user_id}", headers=c.admin.headers, json={"role": role})

    # the member belongs to two projects only
    put_member(c.project_ids["Alpha"], c.member.id, "editor")
    put_member(c.project_ids["Beta Billing"], c.member.id, "viewer")
    # two diagrams in one project
    for key, title in (("a", "One"), ("b", "Two")):
        s.client.post(
            "/diagrams",
            headers=c.admin.headers,
            json={
                "title": title,
                "content": {"id": key, "name": title, "databaseType": "postgresql"},
                "projectId": c.project_ids["Alpha"],
            },
        )
    return c


class TestAdminUsers:
    """describe('GET /admin/users')"""

    def test_returns_a_page_with_the_total_and_the_paging_used(self, ctx):
        res = ctx.get("/admin/users?limit=4", ctx.admin)
        assert res.status_code == 200
        body = res.json()
        assert len(body["items"]) == 4
        assert body["total"] == 9
        assert body["page"] == 1
        assert body["limit"] == 4

    def test_walks_every_user_exactly_once_across_pages_in_a_stable_order(self, ctx):
        seen: list[str] = []
        for page in (1, 2, 3):
            res = ctx.get(f"/admin/users?limit=4&page={page}", ctx.admin)
            seen.extend(u["id"] for u in res.json()["items"])
        assert len(seen) == 9
        assert len(set(seen)) == 9
        assert seen[0] == ctx.admin.id

    def test_returns_no_items_but_the_real_total_past_the_last_page(self, ctx):
        res = ctx.get("/admin/users?limit=4&page=9", ctx.admin)
        assert res.json()["items"] == []
        assert res.json()["total"] == 9

    def test_searches_emails_ignoring_case_and_counts_only_the_matches(self, ctx):
        res = ctx.get("/admin/users?q=CORP", ctx.admin)
        assert res.json()["total"] == 5
        assert all("corp" in u["email"] for u in res.json()["items"])
        assert ctx.get("/admin/users?q=ann", ctx.admin).json()["total"] == 1
        assert ctx.get("/admin/users?q=nobody", ctx.admin).json()["total"] == 0

    def test_searches_within_a_page_window_page_2_of_a_search(self, ctx):
        res = ctx.get("/admin/users?q=corp&limit=2&page=3", ctx.admin)
        assert len(res.json()["items"]) == 1
        assert res.json()["total"] == 5

    def test_treats_percent_and_underscore_in_the_search_as_plain_characters(self, ctx):
        # unescaped, "%" would match everyone and "_" any single character
        assert ctx.get("/admin/users?q=%25", ctx.admin).json()["total"] == 0
        assert ctx.get("/admin/users?q=_", ctx.admin).json()["total"] == 1
        assert ctx.get("/admin/users?q=r_s", ctx.admin).json()["total"] == 1
        assert ctx.get("/admin/users?q=rXs", ctx.admin).json()["total"] == 0

    def test_ignores_a_blank_search(self, ctx):
        assert ctx.get("/admin/users?q=%20%20", ctx.admin).json()["total"] == 9

    def test_rejects_values_outside_the_allowed_range(self, ctx):
        for qs in ["page=0", "limit=0", "limit=101", "page=x", "limit=2.5"]:
            assert ctx.get(f"/admin/users?{qs}", ctx.admin).status_code == 400, qs

    def test_stays_admin_only(self, ctx):
        assert ctx.get("/admin/users", ctx.member).status_code == 404
        assert ctx.get("/admin/users").status_code == 401


class TestAdminProjects:
    """describe('GET /admin/projects')"""

    def test_pages_the_projects_by_name(self, ctx):
        first = ctx.get("/admin/projects?limit=4", ctx.admin).json()
        assert first["total"] == 6
        assert [p["name"] for p in first["items"]] == ["Alpha", "Beta Billing", "Delta", "Epsilon"]
        second = ctx.get("/admin/projects?limit=4&page=2", ctx.admin).json()
        assert [p["name"] for p in second["items"]] == ["Gamma", "Zeta 100%"]

    def test_searches_the_name_and_the_web_address(self, ctx):
        assert ctx.get("/admin/projects?q=billing", ctx.admin).json()["total"] == 1
        assert ctx.get("/admin/projects?q=Beta-Bill", ctx.admin).json()["total"] == 1
        assert ctx.get("/admin/projects?q=%25", ctx.admin).json()["total"] == 1
        # every name or address except "Epsilon" contains an "a"
        assert ctx.get("/admin/projects?q=a", ctx.admin).json()["total"] == 5

    def test_includes_member_and_diagram_counts(self, ctx):
        items = ctx.get("/admin/projects?q=alpha", ctx.admin).json()["items"]
        alpha = next(p for p in items if p["name"] == "Alpha")
        assert alpha["members"] == 1
        assert alpha["diagrams"] == 2


class TestProjects:
    """describe('GET /projects (what a signed-in user can work in)')"""

    def test_shows_a_member_only_the_projects_they_were_assigned(self, ctx):
        res = ctx.get("/projects", ctx.member).json()
        assert res["total"] == 2
        assert [p["name"] for p in res["items"]] == ["Alpha", "Beta Billing"]
        assert [p["role"] for p in res["items"]] == ["editor", "viewer"]

    def test_shows_a_user_with_no_assignments_nothing(self, ctx):
        res = ctx.get("/projects", ctx.stranger).json()
        assert res["items"] == []
        assert res["total"] == 0

    def test_never_leaks_other_projects_through_search_or_paging(self, ctx):
        # "Gamma" exists, but this member is not in it
        assert ctx.get("/projects?q=gamma", ctx.member).json()["total"] == 0
        assert ctx.get("/projects?q=a", ctx.member).json()["total"] == 2
        paged = ctx.get("/projects?limit=1&page=2", ctx.member).json()
        assert [p["name"] for p in paged["items"]] == ["Beta Billing"]
        assert paged["total"] == 2
        assert ctx.get("/projects?page=3&limit=1", ctx.member).json()["items"] == []

    def test_shows_an_admin_every_project_paged_and_searchable(self, ctx):
        res = ctx.get("/projects?limit=3", ctx.admin).json()
        assert res["total"] == 6
        assert len(res["items"]) == 3
        assert all(p["role"] == "owner" for p in res["items"])
        assert ctx.get("/projects?q=zeta", ctx.admin).json()["total"] == 1

    def test_reports_how_many_diagrams_each_project_holds(self, ctx):
        alpha = next(p for p in ctx.get("/projects?q=alpha", ctx.member).json()["items"] if p["name"] == "Alpha")
        assert alpha["diagramCount"] == 2
        beta = next(p for p in ctx.get("/projects?q=beta", ctx.member).json()["items"] if p["name"] == "Beta Billing")
        assert beta["diagramCount"] == 0

    def test_requires_a_session(self, ctx):
        assert ctx.get("/projects").status_code == 401


class TestProjectByRef:
    """describe('GET /projects/:ref')"""

    def test_finds_a_project_by_its_web_address_ignoring_case(self, ctx):
        for ref in ["Alpha", "alpha", "ALPHA"]:
            res = ctx.get(f"/projects/{ref}", ctx.member)
            assert res.status_code == 200, ref
            body = res.json()
            assert body["id"] == ctx.project_ids["Alpha"]
            assert body["slug"] == "Alpha"
            assert body["role"] == "editor"

    def test_finds_a_project_by_id(self, ctx):
        body = ctx.get(f"/projects/{ctx.project_ids['Beta Billing']}", ctx.member).json()
        assert body["slug"] == "Beta-Billing"
        assert body["role"] == "viewer"

    def test_hides_projects_the_user_is_not_in_exactly_like_missing_ones(self, ctx):
        assert ctx.get("/projects/Gamma", ctx.member).status_code == 404
        assert ctx.get(f"/projects/{ctx.project_ids['Gamma']}", ctx.member).status_code == 404
        assert ctx.get("/projects/does-not-exist", ctx.member).status_code == 404
        assert ctx.get("/projects/Alpha", ctx.stranger).status_code == 404

    def test_lets_an_admin_open_any_project_as_its_owner(self, ctx):
        res = ctx.get("/projects/Gamma", ctx.admin)
        assert res.status_code == 200
        assert res.json()["role"] == "owner"

    def test_requires_a_session(self, ctx):
        assert ctx.get("/projects/Alpha").status_code == 401


class TestDiagramsByProject:
    """describe('GET /diagrams?projectId')"""

    @staticmethod
    def titles_of(ctx: Ctx, qs: str, who: TestUser) -> list[str]:
        return sorted(d["title"] for d in ctx.get(f"/diagrams{qs}", who).json())

    def test_keeps_to_the_diagrams_of_one_project(self, ctx):
        assert self.titles_of(ctx, f"?projectId={ctx.project_ids['Alpha']}", ctx.admin) == ["One", "Two"]
        assert self.titles_of(ctx, f"?projectId={ctx.project_ids['Beta Billing']}", ctx.admin) == []

    def test_still_shows_a_member_only_what_the_project_lets_them_see(self, ctx):
        assert self.titles_of(ctx, f"?projectId={ctx.project_ids['Alpha']}", ctx.member) == ["One", "Two"]
        # a project they do not belong to answers with nothing, not an error
        assert self.titles_of(ctx, f"?projectId={ctx.project_ids['Gamma']}", ctx.member) == []
        assert self.titles_of(ctx, f"?projectId={ctx.project_ids['Alpha']}", ctx.stranger) == []

    def test_rejects_an_id_that_is_not_a_uuid(self, ctx):
        assert ctx.get("/diagrams?projectId=nope", ctx.admin).status_code == 400
