"""Port of node-reference:server/test/lint-cli-shape.test.ts (5 cases). White-box: qbase_server.cli.lint (module not built yet).

Contract: see tests/unit/test_lint_cli.py (run_cli(argv, io) -> exit code; io has read_file, out, err).
"""

from __future__ import annotations

import json
import re

from helpers import impl


def run(data):
    class Io:
        o = ""
        e = ""

        def read_file(self, _p):
            return json.dumps(data)

        def out(self, t):
            self.o += t

        def err(self, t):
            self.e += t

    io = Io()
    return impl("qbase_server.cli.lint").run_cli(["d.json"], io), io.o, io.e


FIELD = {"id": "f", "name": "id", "type": {"name": "integer"}, "primaryKey": True, "unique": False, "nullable": False}


class TestLintCliInputShape:
    def test_exits_2_not_a_crash_for_a_table_without_fields(self):
        code, _, err = run({"tables": [{"id": "t", "name": "users"}]})
        assert code == 2
        assert re.search(r'table "users" has no "fields" array', err)

    def test_exits_2_for_the_same_fault_inside_the_server_wrapper(self):
        code, _, err = run({"title": "x", "content": {"tables": [{"id": "t", "name": "users", "fields": "nope"}]}})
        assert code == 2
        assert re.search(r"cannot read input", err)

    def test_exits_2_for_a_table_that_is_not_an_object_a_field_without_a_type_and_bad_indexes(self):
        assert run({"tables": [None]})[0] == 2
        assert run({"tables": [{"id": "t", "name": "a", "fields": [{"id": "f", "name": "id"}]}]})[0] == 2
        assert run({"tables": [{"id": "t", "name": "a", "fields": [FIELD], "indexes": [{"id": "i"}]}]})[0] == 2
        assert run({"tables": [{"id": "t", "name": "a", "fields": [FIELD]}], "relationships": {}})[0] == 2

    def test_still_lints_a_well_formed_diagram(self):
        code, _, err = run({"tables": [{"id": "t", "name": "users", "fields": [FIELD]}]})
        assert code in (0, 1)
        assert err == ""

    def test_exits_2_for_a_field_without_a_name_and_for_content_whose_tables_are_not_a_list(self):
        nameless = {"id": "f", "type": {"name": "integer"}}
        assert run({"tables": [{"id": "t", "name": "a", "fields": [nameless]}]})[0] == 2
        assert run({"content": {"tables": "nope"}})[0] == 2
        assert run({"content": {"tables": {}}})[0] == 2
        assert run({"content": {"nothing": True}})[0] == 2
