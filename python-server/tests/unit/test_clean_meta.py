"""The cleanMeta half of node-reference:server/test/audit-meta.test.ts (4 of 18 cases; the 14 route cases are in
tests/blackbox/test_audit_meta.py). White-box: qbase_server.audit.audit.clean_meta (module not built yet).

Contract chosen: clean_meta(dict | None) -> dict | None, keys as stored (camelCase); None values count as unset (Node's
undefined); the name is cut to 100 characters; the input is not changed.
"""

from __future__ import annotations

import json

from helpers import impl


def clean():
    return impl("qbase_server.audit.audit").clean_meta


class TestCleanMeta:
    def test_is_null_when_there_is_nothing_to_keep(self):
        assert clean()(None) is None
        assert clean()({}) is None
        assert clean()({"projectId": None}) is None

    def test_drops_unset_fields_and_keeps_the_rest_as_given(self):
        given = {"projectId": "p", "targetUserId": None, "role": "editor", "version": 3, "changed": ["password"]}
        assert clean()(given) == {"projectId": "p", "role": "editor", "version": 3, "changed": ["password"]}

    def test_cuts_a_long_name_to_100_characters_and_does_not_touch_what_it_was_given(self):
        given = {"name": "n" * 500}
        assert len(clean()(given)["name"]) == 100
        assert len(given["name"]) == 500

    def test_stays_inside_the_1_kb_the_table_allows_even_with_the_longest_name(self):
        zero = "00000000-0000-0000-0000-000000000000"
        largest = clean()(
            {
                "projectId": zero,
                "targetUserId": zero,
                "linkId": zero,
                "role": "editor",
                "access": "signed_in",
                "version": 2_147_483_647,
                "name": "\U0001F600" * 500,
                "changed": ["password", "isAdmin", "isActive"],
            }
        )
        assert len(json.dumps(largest, separators=(",", ":"), ensure_ascii=False).encode()) <= 1024
