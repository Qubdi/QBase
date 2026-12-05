"""Port of node-reference:server/test/comments-removed.test.ts (3 cases), black-box.

Node asked the app (`hasRoute`) and imported AUDIT_ACTIONS / AUDIT_GROUPS. Over HTTP and SQL:
- a route that does not exist answers 404, so every removed comment route must 404 for every method;
- the audit action list is only in source (node-reference:server/src/audit/audit.ts), so it is a literal below; what the server
  shows of it is checked as well: the group names /admin/audit accepts, and no comment table or audit row.
"""

from __future__ import annotations

import uuid

import pytest

from helpers import Session, TestUser, impl

AUDIT_ACTIONS = list(impl("qbase.audit.audit").AUDIT_ACTIONS)  # the server's own list

AUDIT_GROUPS = list(impl("qbase.audit.audit").AUDIT_GROUPS)


@pytest.fixture(scope="module")
def admin(module_session: Session) -> TestUser:
    return module_session.register_user("admin@example.com")


# The comments feature was removed (migration 0018_drop_comments): nothing of it
# is left to call, log or filter by.
class TestCommentsAreGone:
    """describe('comments are gone'): one app for the file (beforeAll)"""

    def test_has_no_comment_routes_on_share_links(self, module_session, admin):
        s = module_session
        diagram = s.create_diagram(admin)
        made = s.client.post(f"/diagrams/{diagram}/share-links", headers=admin.headers, json={"access": "anyone"})
        assert made.status_code == 201, made.text
        token = made.json()["token"]
        # a real token: the link itself is there, so a 404 below is about the missing comment routes
        s.client.post(f"/diagrams/{diagram}/publish", headers=admin.headers, json={})
        assert s.client.get(f"/s/{token}").status_code == 200
        for method in ["GET", "POST", "PUT", "PATCH", "DELETE"]:
            for url in [
                f"/s/{token}/comments",
                f"/s/{token}/comments/{uuid.uuid4()}",
                f"/s/{token}/comments/{uuid.uuid4()}/resolve",
            ]:
                res = s.client.request(method, url)
                assert res.status_code == 404, f"{method} {url}"

    def test_logs_and_filters_no_comment_actions(self, module_session, admin, db):
        assert [a for a in AUDIT_ACTIONS if a.startswith("comment.")] == []
        assert "comments" not in AUDIT_GROUPS
        s = module_session
        # observable: the real groups are accepted, the removed one is not (export takes the same filter)
        for group in AUDIT_GROUPS:
            assert s.client.get(f"/admin/audit?group={group}", headers=admin.headers).status_code == 200
        assert s.client.get("/admin/audit/export?group=comments", headers=admin.headers).status_code == 400
        # nothing of it is logged or stored
        assert db.execute("select count(*) from audit_log where action like 'comment.%'").fetchone()[0] == 0
        assert db.execute("select to_regclass('public.comments')").fetchone()[0] is None

    def test_refuses_the_removed_filter_group(self, module_session, admin):
        res = module_session.client.get("/admin/audit?group=comments", headers=admin.headers)
        assert res.status_code == 400
