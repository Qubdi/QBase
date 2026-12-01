"""Port of node-reference:server/test/hash.test.ts (7 cases). White-box: qbase_server.lib.hash (module not built yet).

Contract chosen for the Python module: stable_stringify(value) -> str (compact JSON, object keys sorted recursively,
non-ASCII kept) and diagram_hash(title, content) -> str (sha256 hex of stable_stringify({"title", "content"}), the
top-level "updatedAt" of an object content left out). Node's "undefined properties are absent" has no Python
counterpart (JSON has no undefined), so that case checks that a missing key and a key that was never there agree.
"""

from __future__ import annotations

from helpers import impl


def h():
    return impl("qbase_server.lib.hash")


class TestStableStringify:
    def test_ignores_key_order_at_every_depth(self):
        a = {"a": 1, "b": {"c": 2, "d": [1, {"y": 1, "x": 2}]}}
        b = {"b": {"d": [1, {"x": 2, "y": 1}], "c": 2}, "a": 1}
        assert h().stable_stringify(a) == h().stable_stringify(b)

    def test_keeps_array_order_significant(self):
        assert h().stable_stringify([1, 2]) != h().stable_stringify([2, 1])

    def test_treats_absent_properties_as_absent(self):
        built = {"a": 1}
        built.setdefault("c", 3)
        del built["c"]
        assert h().stable_stringify(built) == h().stable_stringify({"a": 1})

    def test_handles_primitives_and_null(self):
        assert h().stable_stringify(None) == "null"
        assert h().stable_stringify("x") == '"x"'
        assert h().stable_stringify(3) == "3"


class TestDiagramHash:
    content = {"name": "Shop", "tables": [{"id": "t1", "name": "users"}]}

    def test_is_stable_across_key_order(self):
        reordered = {"tables": self.content["tables"], "name": "Shop"}
        assert h().diagram_hash("T", reordered) == h().diagram_hash("T", self.content)

    def test_changes_when_content_or_title_changes(self):
        base = h().diagram_hash("T", self.content)
        assert h().diagram_hash("T2", self.content) != base
        changed = {**self.content, "tables": [{"id": "t1", "name": "x"}]}
        assert h().diagram_hash("T", changed) != base

    def test_ignores_the_top_level_updated_at_only(self):
        base = h().diagram_hash("T", {**self.content, "updatedAt": "a"})
        assert h().diagram_hash("T", {**self.content, "updatedAt": "b"}) == base
        one = {**self.content, "tables": [{"id": "t1", "name": "users", "updatedAt": "a"}]}
        two = {**self.content, "tables": [{"id": "t1", "name": "users", "updatedAt": "b"}]}
        assert h().diagram_hash("T", one) != h().diagram_hash("T", two)
