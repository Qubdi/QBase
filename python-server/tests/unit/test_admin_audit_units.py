"""Unit half of node-reference:server/test/admin-audit.test.ts (5 of 23 cases; the 18 route cases are in
tests/blackbox/test_admin_audit_list.py). White-box: qbase_server.audit.audit and qbase_server.audit.activity
(modules not built yet).

Contract chosen: audit.AUDIT_ACTIONS (iterable of str), audit.AUDIT_GROUP_NAMES (iterable of str),
audit.actions_in_group(name) -> list[str]; activity.encode_cursor({"at": str, "id": int}) -> str and
activity.decode_cursor(text) -> dict | None (None for anything this server did not issue; the "at" has six decimals).
"""

from __future__ import annotations

import base64

from helpers import impl


def audit():
    return impl("qbase_server.audit.audit")


def activity():
    return impl("qbase_server.audit.activity")


class TestAuditGroups:
    def test_puts_every_action_in_exactly_one_group(self):
        a = audit()
        for action in a.AUDIT_ACTIONS:
            groups = [g for g in a.AUDIT_GROUP_NAMES if action in a.actions_in_group(g)]
            assert len(groups) == 1, action

    def test_has_no_empty_group(self):
        a = audit()
        for group in a.AUDIT_GROUP_NAMES:
            assert len(a.actions_in_group(group)) > 0, group


class TestActivityCursor:
    def test_round_trips(self):
        cursor = {"at": "2021-06-01T12:00:00.123456Z", "id": 987654321}
        assert activity().decode_cursor(activity().encode_cursor(cursor)) == cursor

    def test_accepts_the_last_day_of_a_month_and_a_leap_day(self):
        for at in ["2021-01-31T23:59:59.999999Z", "2024-02-29T00:00:00.000000Z"]:
            cursor = {"at": at, "id": 1}
            assert activity().decode_cursor(activity().encode_cursor(cursor)) == cursor

    def test_refuses_anything_this_server_did_not_issue(self):
        def encode(text: str) -> str:
            return base64.urlsafe_b64encode(text.encode()).rstrip(b"=").decode()

        for bad in [
            "",
            "hello",
            encode("2021-06-01T12:00:00Z|5"),  # no microseconds
            encode("2021-06-01T12:00:00.123456Z|-5"),
            encode("2021-06-01T12:00:00.123456Z|5; drop table audit_log"),
            encode("2021-06-01T12:00:00.123456Z'|5"),
            encode("2021-13-45T99:00:00.123456Z|5"),  # not a real time
            encode("2021-02-31T12:00:00.123456Z|5"),  # no such day
            encode("2021-04-31T12:00:00.123456Z|5"),
            encode("2021-06-01T12:00:00.123456Z|99999999999999999999"),
        ]:
            assert activity().decode_cursor(bad) is None, bad
