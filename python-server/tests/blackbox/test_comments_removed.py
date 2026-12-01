"""Port of node-reference:server/test/comments-removed.test.ts (3 cases), black-box.

Node asked the app (`hasRoute`) and imported AUDIT_ACTIONS / AUDIT_GROUPS. Over HTTP and SQL:
- a route that does not exist answers 404, so every removed comment route must 404 for every method;
- the audit action list is only in source (node-reference:server/src/audit/audit.ts), so it is a literal below; what the server
  shows of it is checked as well: the group names /admin/audit accepts, and no comment table or audit row.
"""

from __future__ import annotations

import pytest

from helpers import Session, TestUser

# copied from AUDIT_ACTIONS in node-reference:server/src/audit/audit.ts
AUDIT_ACTIONS = [
    "user.register", "user.create", "user.update", "user.delete", "user.disable", "user.enable",
    "user.sign_out", "user.sign_in", "user.logout", "user.sign_in_failed", "user.password_check_failed",
    "user.locked", "user.password_change",
    "mfa.setup", "mfa.enable", "mfa.disable", "mfa.reset", "mfa.recovery_used", "mfa.recovery_renew", "mfa.failed",
    "project.create", "project.update", "project.delete", "project.member_set", "project.member_remove",
    "diagram.create", "diagram.update", "diagram.delete", "diagram.publish",
    "share.create", "share.update", "share.revoke", "share.regenerate",
    "connection.create", "connection.update", "connection.delete",
    "drift.configure", "drift.check", "drift.dismiss", "lint.configure", "introspect.run", "audit.export",
]  # fmt: skip

# the keys of AUDIT_GROUPS in the same file
AUDIT_GROUPS = ["users", "projects", "diagrams", "sharing", "checks", "exports"]


@pytest.fixture(scope="module")
def admin(module_session: Session) -> TestUser:
    return module_session.register_user("admin@example.com")


# The comments feature was removed (migration 0018_drop_comments): nothing of it
# is left to call, log or filter by.
class TestCommentsAreGone:
    """describe('comments are gone'): one app for the file (beforeAll)"""

    def test_has_no_comment_routes_on_share_links(self, module_session, admin):
        for method in ["GET", "POST", "PUT", "PATCH", "DELETE"]:
            for url in [
                "/s/:token/comments",
                "/s/:token/comments/:commentId",
                "/s/:token/comments/:commentId/resolve",
            ]:
                res = module_session.client.request(method, url)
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
