"""Port of shared/__tests__/drift.test.ts (13 cases). White-box: qbase.shared.drift (module not built yet).

Contract: functions are the TypeScript names in snake_case (classify_change, to_drift_items, count_by_severity,
worst_severity, drift_signature, rename_hints); changes, items and renames are plain dicts/lists with the TypeScript
keys unchanged (camelCase). worst_severity / drift_signature accept items that carry only the keys they need
(severity, id, optional change).
"""

from __future__ import annotations

from helpers import impl


def _m():
    return impl("qbase.shared.drift")


def classify_change(c):
    return _m().classify_change(c)


def to_drift_items(changes):
    return _m().to_drift_items(changes)


def count_by_severity(items):
    return _m().count_by_severity(items)


def worst_severity(items):
    return _m().worst_severity(items)


def drift_signature(items):
    return _m().drift_signature(items)


def rename_hints(renames):
    return _m().rename_hints(renames)


def col(name: str, **over) -> dict:
    return {
        "name": name, "type": "text", "nullable": True, "primaryKey": False, "unique": False, "default": None,
        "length": None, "precision": None, "scale": None, "identity": False, "comment": None,
        **over,
    }


def table(key: str) -> dict:
    return {
        "key": key, "schema": "public", "name": key.split(".")[1], "isView": False, "comment": None,
        "columns": [], "indexes": [],
    }


def added(column: dict) -> dict:
    return {"id": f"column_added:public.t.{column['name']}", "kind": "column_added", "tableKey": "public.t", "column": column}


def changed(fields: list[dict]) -> dict:
    return {
        "id": "column_changed:public.t.c", "kind": "column_changed", "tableKey": "public.t",
        "before": col("c"), "after": col("c"), "changes": fields,
    }


def ch(field: str, from_="a", to="b") -> dict:
    return {"field": field, "from": from_, "to": to}


class TestClassifyChangeTheSpecSeverities:
    def test_a_dropped_column_is_breaking_and_only_in_the_diagram(self):
        assert classify_change(
            {"id": "x", "kind": "column_removed", "tableKey": "public.t", "column": col("c")}
        ) == {"category": "only_in_diagram", "severity": "breaking"}

    def test_a_retyped_column_is_breaking_and_differs(self):
        assert classify_change(changed([ch("type", "text", "integer")])) == {"category": "differs", "severity": "breaking"}
        # even together with harmless changes
        assert classify_change(changed([ch("comment"), ch("type")]))["severity"] == "breaking"

    def test_a_new_nullable_column_is_a_warning_and_only_in_the_database(self):
        assert classify_change(added(col("c", nullable=True))) == {"category": "only_in_database", "severity": "warning"}

    def test_a_changed_comment_or_default_is_only_information(self):
        assert classify_change(changed([ch("comment")])) == {"category": "differs", "severity": "info"}
        assert classify_change(changed([ch("default")]))["severity"] == "info"
        assert classify_change(changed([ch("comment"), ch("default")]))["severity"] == "info"
        assert classify_change(
            {"id": "x", "kind": "table_comment_changed", "tableKey": "public.t", "from": None, "to": "x"}
        ) == {"category": "differs", "severity": "info"}


class TestClassifyChangeTheRest:
    def test_a_new_required_column_without_a_default_is_breaking_with_one_it_is_a_warning(self):
        assert classify_change(added(col("c", nullable=False)))["severity"] == "breaking"
        assert classify_change(added(col("c", nullable=False, default="0")))["severity"] == "warning"
        assert classify_change(added(col("c", nullable=False, identity=True)))["severity"] == "warning"

    def test_other_attribute_changes_are_warnings(self):
        for f in ["nullable", "primaryKey", "unique", "identity", "length", "precision", "scale"]:
            assert classify_change(changed([ch(f)]))["severity"] == "warning", f

    def test_tables_new_is_information_dropped_is_breaking(self):
        assert classify_change({"id": "x", "kind": "table_added", "table": table("public.t")}) == {
            "category": "only_in_database", "severity": "info",
        }
        assert classify_change({"id": "x", "kind": "table_removed", "table": table("public.t")}) == {
            "category": "only_in_diagram", "severity": "breaking",
        }

    def test_indexes_and_relationships(self):
        index = {"name": "i", "unique": False, "columns": ["a"]}
        assert classify_change({"id": "x", "kind": "index_added", "tableKey": "t", "index": index})["severity"] == "info"
        assert classify_change({"id": "x", "kind": "index_removed", "tableKey": "t", "index": index})["severity"] == "info"
        assert classify_change(
            {"id": "x", "kind": "index_removed", "tableKey": "t", "index": {**index, "unique": True}}
        )["severity"] == "warning"
        relationship = {"name": "f", "fromTable": "a", "fromColumns": ["x"], "toTable": "b", "toColumns": ["y"]}
        assert classify_change({"id": "x", "kind": "relationship_added", "relationship": relationship}) == {
            "category": "only_in_database", "severity": "info",
        }
        assert classify_change({"id": "x", "kind": "relationship_removed", "relationship": relationship}) == {
            "category": "only_in_diagram", "severity": "warning",
        }
        assert classify_change(
            {"id": "x", "kind": "relationship_changed", "before": relationship, "after": relationship}
        ) == {"category": "differs", "severity": "warning"}


class TestItemsCountsAndSignatures:
    changes = [
        {"id": "b", "kind": "table_added", "table": table("public.new")},
        {"id": "a", "kind": "column_removed", "tableKey": "public.t", "column": col("c")},
        added(col("z")),
        added(col("y")),
    ]

    def test_sorts_most_serious_first_then_by_id_and_carries_readable_text(self):
        items = to_drift_items(self.changes)
        assert [i["severity"] for i in items] == ["breaking", "warning", "warning", "info"]
        assert [i["id"] for i in items] == ["a", "column_added:public.t.y", "column_added:public.t.z", "b"]
        assert items[0]["summary"] == "Remove column public.t.c"

    def test_counts_per_severity_and_finds_the_worst(self):
        items = to_drift_items(self.changes)
        assert count_by_severity(items) == {"breaking": 1, "warning": 2, "info": 1}
        assert worst_severity(items) == "breaking"
        assert worst_severity([]) is None
        assert worst_severity([{"severity": "info"}, {"severity": "warning"}]) == "warning"

    def test_gives_equal_signatures_to_equal_drift_regardless_of_order_and_different_ones_to_different_drift(self):
        items = to_drift_items(self.changes)
        assert drift_signature(items) == drift_signature(list(reversed(items)))
        assert drift_signature(items) != drift_signature(items[1:])
        assert drift_signature([]) == ""
        # a change in severity is a different signature
        assert drift_signature([{"id": "x", "severity": "info"}]) != drift_signature([{"id": "x", "severity": "warning"}])

    def test_treats_a_second_change_to_the_same_column_as_different_drift(self):
        def type_change(to: str) -> dict:
            return {
                "id": "column_changed:public.t.c", "kind": "column_changed", "tableKey": "public.t",
                "before": col("c"), "after": {**col("c"), "type": to},
                "changes": [{"field": "type", "from": "integer", "to": to}],
            }

        first = to_drift_items([type_change("bigint")])
        second = to_drift_items([type_change("text")])
        assert first[0]["id"] == second[0]["id"]
        assert drift_signature(first) != drift_signature(second)
        # the same change again is still the same drift
        assert drift_signature(to_drift_items([type_change("bigint")])) == drift_signature(first)

    def test_words_rename_hints(self):
        r = [
            {"id": "1", "entity": "table", "tableKey": "public.a", "from": "public.a", "to": "public.b", "score": 1, "followUps": []},
            {"id": "2", "entity": "column", "tableKey": "public.a", "from": "x", "to": "y", "score": 1, "followUps": []},
        ]
        assert rename_hints(r) == [
            "public.a may have been renamed to public.b",
            "public.a.x may have been renamed to y",
        ]
