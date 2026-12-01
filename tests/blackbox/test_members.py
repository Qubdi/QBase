"""Port of node-reference:server/test/members.test.ts (4 cases): the read-only member list of a diagram. Black-box.

Case names are the Node titles in snake_case, grouped in classes like the `describe` blocks.
"""

from __future__ import annotations

import pytest

from helpers import Session, TestUser


class Ctx:
    admin: TestUser
    bob: TestUser
    carol: TestUser
    stranger: TestUser
    diagram_id: str
    s: Session

    def list(self, who: TestUser):
        return self.s.client.get(f"/diagrams/{self.diagram_id}/members", headers=who.headers)


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.admin = s.register_user("admin@example.com")
    c.bob = s.register_user("bob@example.com")
    c.carol = s.register_user("carol@example.com")
    c.stranger = s.register_user("stranger@example.com")
    c.diagram_id = s.create_diagram(c.admin)
    s.grant(c.bob, "viewer")
    s.grant(c.carol, "editor")
    return c


class TestDiagramMembersReadOnly:
    """describe('diagram members (read-only)'): access comes from the project and is granted by an admin"""

    def test_lists_the_project_members_with_their_roles_to_people_who_can_edit(self, ctx):
        for who in [ctx.admin, ctx.carol]:
            res = ctx.list(who)
            assert res.status_code == 200
            roles = {m["email"]: m["role"] for m in res.json()}
            assert roles == {
                "bob@example.com": "viewer",
                "carol@example.com": "editor",
            }

    def test_keeps_the_list_of_emails_from_a_viewer(self, ctx):
        res = ctx.list(ctx.bob)
        assert res.status_code == 403
        assert res.json() == {"error": "forbidden"}
        assert "@" not in res.text

    def test_hides_the_list_from_strangers_and_anonymous_callers(self, ctx):
        assert ctx.list(ctx.stranger).status_code == 404
        anon = ctx.s.client.get(f"/diagrams/{ctx.diagram_id}/members")
        assert anon.status_code == 401

    def test_no_longer_lets_anyone_add_change_or_remove_diagram_members(self, ctx):
        c = ctx.s.client
        add = c.post(
            f"/diagrams/{ctx.diagram_id}/members",
            headers=ctx.admin.headers,
            json={"email": ctx.stranger.email, "role": "viewer"},
        )
        assert add.status_code == 404
        patch = c.patch(
            f"/diagrams/{ctx.diagram_id}/members/{ctx.bob.id}", headers=ctx.admin.headers, json={"role": "editor"}
        )
        assert patch.status_code == 404
        delete = c.delete(f"/diagrams/{ctx.diagram_id}/members/{ctx.bob.id}", headers=ctx.admin.headers)
        assert delete.status_code == 404
        # and nothing changed
        assert len(ctx.list(ctx.admin).json()) == 2
