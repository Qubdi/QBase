"""Port of node-reference:server/test/nul-text-unit.test.ts (6 cases). White-box: qbase_server.lib.depth and qbase_server.lib.pg_errors
(modules not built yet).

Contract chosen: `contains_nul(value) -> bool` over parsed JSON (str, int, float, bool, None, list, dict; keys are
checked too) without recursion; `is_unstorable_text(error) -> bool` is True for a psycopg error whose sqlstate is
22021 or 22P05, on the error itself or on its `__cause__` (Node: `cause`); other errors and None give False.
"""

from __future__ import annotations

import psycopg.errors

from helpers import impl


def depth():
    return impl("qbase_server.lib.depth")


def pg_errors():
    return impl("qbase_server.lib.pg_errors")


class TestContainsNulSrv047:
    def test_finds_a_nul_in_a_string_a_key_or_anywhere_inside_arrays_and_objects(self):
        assert depth().contains_nul("a\u0000b") is True
        assert depth().contains_nul({"k\u0000": 1}) is True
        assert depth().contains_nul({"tables": [{"name": "x", "notes": ["ok", "a\u0000"]}]}) is True

    def test_leaves_ordinary_content_alone_including_the_text_backslash_u0000(self):
        assert (
            depth().contains_nul({"name": "plain", "n": 3, "ok": True, "none": None, "list": [1, "two"]}) is False
        )
        assert depth().contains_nul("\\u0000") is False

    def test_does_not_recurse_so_very_deep_content_cannot_overflow_the_stack(self):
        deep: object = "x"
        for _ in range(50_000):
            deep = [deep]
        assert depth().contains_nul(deep) is False

    def test_copes_with_a_very_wide_array(self):
        assert depth().contains_nul(["x"] * 500_000) is False




class TestIsUnstorableTextSrv047:
    def test_knows_the_two_postgres_codes_on_the_error_or_its_cause(self):
        errors = pg_errors()
        assert errors.is_unstorable_text(psycopg.errors.lookup("22021")("x")) is True
        wrapped = Exception("wrapped")
        wrapped.__cause__ = psycopg.errors.lookup("22P05")("x")
        assert errors.is_unstorable_text(wrapped) is True

    def test_does_not_take_other_errors_for_it(self):
        errors = pg_errors()
        assert errors.is_unstorable_text(psycopg.errors.lookup("23505")("x")) is False
        assert errors.is_unstorable_text(Exception("plain")) is False
        assert errors.is_unstorable_text(None) is False
