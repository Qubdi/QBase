"""Port of shared/__tests__/reconcile.test.ts (46 cases). White-box: qbase_shared.reconcile (module not built yet).

Contract (same as test_reconcile_rename_pairing.py): functions are the TypeScript names in snake_case, data is plain
dicts/lists with the TypeScript keys unchanged (camelCase). `reconcile(left, right, options=None)` returns the ChangeSet
dict {changes, possibleRenames, matched}; `diff_column(a, b)` returns a list of {field, from, to}. The options dict uses
the TypeScript keys: sourceKeys ({tables: {...}, columns: {...}}), renameThreshold, ignoreComments. The test also
exercises canonical_type, metadata_to_desc and diagram_to_desc, which the TypeScript test imports from schema-desc; they
are read from qbase_shared.schema_desc.
"""

from __future__ import annotations

import json
import time

import pytest

from helpers import impl


def reconcile(left, right, options=None):
    return impl("qbase_shared.reconcile").reconcile(left, right, options)


def diff_column(a, b):
    return impl("qbase_shared.reconcile").diff_column(a, b)


def canonical_type(raw):
    return impl("qbase_shared.schema_desc").canonical_type(raw)


def metadata_to_desc(meta):
    return impl("qbase_shared.schema_desc").metadata_to_desc(meta)


def diagram_to_desc(diagram):
    return impl("qbase_shared.schema_desc").diagram_to_desc(diagram)


def col(name, **over):
    return {
        "name": name, "type": "integer", "nullable": True, "primaryKey": False, "unique": False, "default": None,
        "length": None, "precision": None, "scale": None, "identity": False, "comment": None,
        **over,
    }


def table(name, columns, **over):
    return {
        "key": f"public.{name}", "schema": "public", "name": name, "isView": False, "comment": None,
        "columns": columns, "indexes": [],
        **over,
    }


def rel(name, from_, from_col, to, to_col="id"):
    return {
        "name": name, "fromTable": f"public.{from_}", "fromColumns": [from_col],
        "toTable": f"public.{to}", "toColumns": [to_col],
    }


def schema(tables, relationships=None):
    return {"tables": tables, "relationships": relationships if relationships is not None else []}


def users():
    return table("users", [
        col("id", primaryKey=True, nullable=False),
        col("email", type="varchar", length="120", nullable=False),
    ])


def kinds(cs):
    return [c["kind"] for c in cs["changes"]]


def is_empty(cs):
    return len(cs["changes"]) == 0 and len(cs["possibleRenames"]) == 0


def match_object(actual, expected):
    """vitest toMatchObject: every expected key matches, extra keys on the actual side are fine"""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and match_object(actual[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return isinstance(actual, list) and len(actual) == len(expected) and all(
            match_object(a, e) for a, e in zip(actual, expected)
        )
    return actual == expected


def ix(name, columns, unique=False):
    return {"name": name, "columns": columns, "unique": unique}


class TestCanonicalType:
    def test_folds_synonyms_spacing_case_and_qbase_style_ids_together(self):
        assert canonical_type("INT4") == "integer"
        assert canonical_type("character varying") == "varchar"
        assert canonical_type("character_varying") == "varchar"
        assert canonical_type("Timestamp  Without Time Zone") == "timestamp"
        assert canonical_type("timestamp with time zone") == "timestamptz"
        assert canonical_type("bool") == "boolean"
        assert canonical_type("float8") == "double precision"
        assert canonical_type("decimal") == "numeric"

    def test_keeps_array_markers_and_unknown_types_as_they_are(self):
        assert canonical_type("int4[]") == "integer[]"
        assert canonical_type("text[][]") == "text[][]"
        assert canonical_type("shop.order_status") == "shop.order status"
        assert canonical_type("hstore") == "hstore"


class TestMetadataToDesc:
    META = {
        "tables": [{"schema": "s", "table": "t", "comment": "about t"}],
        "views": [{"schema": "s", "view_name": "v"}],
        "columns": [
            {"schema": "s", "table": "t", "name": "b", "type": "character varying", "ordinal_position": 2,
             "nullable": False, "character_maximum_length": "40"},
            {"schema": "s", "table": "t", "name": "a", "type": "integer", "ordinal_position": 1,
             "nullable": False, "is_identity": True, "default": "nextval(x)"},
            {"schema": "s", "table": "t", "name": "tags", "type": "text", "ordinal_position": 3,
             "nullable": True, "is_array": True},
            {"schema": "s", "table": "v", "name": "a", "type": "integer", "ordinal_position": 1, "nullable": True},
        ],
        "pk_info": [{"schema": "s", "table": "t", "column": "a"}],
        "indexes": [
            {"schema": "s", "table": "t", "name": "i2", "column": "b", "unique": True, "column_position": 1},
            {"schema": "s", "table": "t", "name": "i1", "column": "a", "unique": False, "column_position": 2},
            {"schema": "s", "table": "t", "name": "i1", "column": "b", "unique": False, "column_position": 1},
        ],
        "fk_info": [
            {"schema": "s", "table": "t", "column": "a", "foreign_key_name": "fk", "reference_schema": "s",
             "reference_table": "u", "reference_column": "id"},
        ],
    }

    def desc(self):
        # the TS test converts once at describe time; converting per test keeps a missing module a test failure
        return metadata_to_desc(self.META)

    def test_orders_columns_canonicalises_types_and_flags_keys_identity_and_arrays(self):
        d = self.desc()
        t = next(x for x in d["tables"] if x["name"] == "t")
        assert [c["name"] for c in t["columns"]] == ["a", "b", "tags"]
        assert match_object(t["columns"][0], {
            "primaryKey": True, "identity": True, "nullable": False, "default": "nextval(x)",
        })
        assert match_object(t["columns"][1], {"type": "varchar", "length": "40", "unique": True})
        assert t["columns"][2]["type"] == "text[]"
        assert t["key"] == "s.t"
        assert t["comment"] == "about t"

    def test_groups_index_rows_by_name_in_column_order(self):
        d = self.desc()
        t = next(x for x in d["tables"] if x["name"] == "t")
        i1 = next((i for i in t["indexes"] if i["name"] == "i1"), None)
        assert i1 is not None and i1["columns"] == ["b", "a"]
        i2 = next((i for i in t["indexes"] if i["name"] == "i2"), None)
        assert match_object(i2, {"unique": True, "columns": ["b"]})

    def test_includes_views_without_indexes_and_one_relationship_per_column_pair(self):
        d = self.desc()
        v = next(x for x in d["tables"] if x["name"] == "v")
        assert v["isView"] is True
        assert v["indexes"] == []
        assert d["relationships"] == [
            {"name": "fk", "fromTable": "s.t", "fromColumns": ["a"], "toTable": "s.u", "toColumns": ["id"]},
        ]


class TestDiagramToDesc:
    DIAGRAM = {
        "tables": [
            {
                "id": "t1", "name": "users", "schema": "public", "comments": "people",
                "fields": [
                    {"id": "f1", "name": "id", "type": {"id": "bigint", "name": "bigint"}, "primaryKey": True,
                     "unique": False, "nullable": False, "increment": True},
                    {"id": "f2", "name": "email", "type": {"id": "varchar", "name": "varchar"}, "primaryKey": False,
                     "unique": True, "nullable": False, "characterMaximumLength": "120"},
                ],
                "indexes": [{"id": "i1", "name": "ix", "unique": True, "fieldIds": ["f2", "ghost"]}],
            },
            {
                "id": "t2", "name": "orders",
                "fields": [
                    {"id": "f3", "name": "id", "type": {"name": "int"}, "primaryKey": True, "unique": False,
                     "nullable": False},
                    {"id": "f4", "name": "user_id", "type": {"name": "int"}, "primaryKey": False, "unique": False,
                     "nullable": True, "isArray": True},
                ],
            },
        ],
        "relationships": [
            {"id": "r1", "name": "orders_user", "sourceTableId": "t1", "targetTableId": "t2",
             "sourceFieldId": "f1", "targetFieldId": "f4"},
            {"id": "r2", "name": "broken", "sourceTableId": "nope", "targetTableId": "t2",
             "sourceFieldId": "f1", "targetFieldId": "f4"},
        ],
    }

    def desc(self):
        return diagram_to_desc(self.DIAGRAM)

    def test_keeps_ids_and_converts_fields_to_canonical_columns(self):
        d = self.desc()
        t = d["tables"][0]
        assert match_object(t, {"key": "public.users", "id": "t1", "comment": "people"})
        assert match_object(t["columns"][0], {"id": "f1", "identity": True, "primaryKey": True, "type": "bigint"})
        assert match_object(t["columns"][1], {"length": "120", "unique": True})
        assert d["tables"][1]["columns"][1]["type"] == "integer[]"

    def test_leaves_out_indexes_it_cannot_express_with_columns_expression_indexes(self):
        d = self.desc()
        # the only index references a field that does not exist, like lower(email) would
        assert d["tables"][0]["indexes"] == []
        ok = diagram_to_desc({
            "tables": [
                {
                    "id": "t", "name": "t",
                    "fields": [
                        {"id": "f", "name": "email", "type": {"name": "text"}, "primaryKey": False, "unique": False,
                         "nullable": True},
                    ],
                    "indexes": [
                        {"id": "i1", "name": "plain", "unique": True, "fieldIds": ["f"]},
                        {"id": "i2", "name": "expr", "unique": False, "fieldIds": []},
                    ],
                },
            ],
        })
        assert ok["tables"][0]["indexes"] == [
            {"id": "i1", "name": "plain", "unique": True, "columns": ["email"]},
        ]

    def test_flips_qbase_relationship_direction_and_skips_dangling_ones(self):
        d = self.desc()
        assert d["relationships"] == [
            {"id": "r1", "name": "orders_user", "fromTable": ".orders", "fromColumns": ["user_id"],
             "toTable": "public.users", "toColumns": ["id"]},
        ]


class TestReconcileIdenticalSchemas:
    def test_reports_nothing(self):
        def orders():
            return table("orders", [col("id", primaryKey=True), col("user_id")])

        a = schema([users(), orders()], [rel("fk", "orders", "user_id", "users")])
        b = schema([users(), orders()], [rel("fk", "orders", "user_id", "users")])
        assert is_empty(reconcile(a, b)) is True

    def test_ignores_foreign_keys_that_point_outside_the_introspected_tables(self):
        a = schema([users()])
        b = schema([users()], [rel("fk_out", "users", "id", "elsewhere")])
        assert is_empty(reconcile(a, b)) is True

    def test_reports_nothing_for_two_empty_schemas(self):
        assert is_empty(reconcile(schema([]), schema([]))) is True


class TestReconcileColumns:
    def test_adds_exactly_the_new_column(self):
        db = users()
        db["columns"].append(col("created_at", type="timestamp"))
        cs = reconcile(schema([users()]), schema([db]))
        assert len(cs["changes"]) == 1
        assert match_object(cs["changes"][0], {
            "kind": "column_added", "id": "column_added:public.users.created_at",
        })

    def test_removes_a_column_that_no_longer_exists(self):
        db = users()
        db["columns"].pop()
        cs = reconcile(schema([users()]), schema([db]))
        assert [c["id"] for c in cs["changes"]] == ["column_removed:public.users.email"]

    def test_does_not_guess_when_two_diagram_columns_share_one_database_column_name(self):
        diagram = table("t", [col("Id"), col("ID")])
        db = table("t", [col("id")])
        cs = reconcile(schema([diagram]), schema([db]))
        # neither diagram column may be matched to the database's `id`
        assert sorted(c["kind"] for c in cs["changes"]) == ["column_added", "column_removed", "column_removed"]

    def test_lists_every_changed_attribute_of_a_column(self):
        db = users()
        db["columns"][1] = col("email", type="text", nullable=True, default="''", unique=True, comment="x")
        cs = reconcile(schema([users()]), schema([db]))
        change = cs["changes"][0]
        assert change["kind"] == "column_changed"
        if change["kind"] == "column_changed":
            assert sorted(c["field"] for c in change["changes"]) == [
                "comment", "default", "length", "nullable", "type", "unique",
            ]
            assert next(c for c in change["changes"] if c["field"] == "type") == {
                "field": "type", "from": "varchar", "to": "text",
            }

    def test_detects_primary_key_identity_precision_and_scale_changes(self):
        a = table("t", [col("n", type="numeric", precision=10, scale=2)])
        b = table("t", [col("n", type="numeric", precision=12, scale=4, primaryKey=True, identity=True)])
        cs = reconcile(schema([a]), schema([b]))
        change = cs["changes"][0]
        if change["kind"] != "column_changed":
            raise AssertionError("expected column_changed")
        assert sorted(c["field"] for c in change["changes"]) == ["identity", "precision", "primaryKey", "scale"]

    def test_ignores_whitespace_only_differences_and_column_name_case(self):
        a = table("t", [col("Name", default=" 1 ")])
        b = table("t", [col("name", default="1")])
        assert is_empty(reconcile(schema([a]), schema([b]))) is True

    def test_diff_column_compares_nothing_when_equal(self):
        assert diff_column(col("a"), col("a")) == []


class TestReconcileTableIdentity:
    def test_adds_and_removes_tables(self):
        cs = reconcile(
            schema([users(), table("legacy", [col("x")])]),
            schema([users(), table("fresh", [col("y", type="text")])]),
        )
        assert sorted(c["id"] for c in cs["changes"]) == ["table_added:public.fresh", "table_removed:public.legacy"]

    def test_keeps_a_table_matched_through_a_local_rename_using_the_stored_source_key(self):
        local = {**users(), "name": "people", "key": "public.people", "id": "tbl1"}
        cs = reconcile(schema([local]), schema([users()]), {"sourceKeys": {"tables": {"tbl1": "public.users"}}})
        assert is_empty(cs) is True
        assert cs["matched"] == [{"diagramKey": "public.people", "dbKey": "public.users", "diagramId": "tbl1"}]

    def test_falls_back_to_the_current_name_when_nothing_is_stored(self):
        local = {**users(), "id": "tbl1"}
        cs = reconcile(schema([local]), schema([users()]))
        assert len(cs["matched"]) == 1
        assert is_empty(cs) is True

    def test_matches_by_name_when_the_schema_differs_but_only_if_unambiguous(self):
        moved = {**users(), "key": "app.users", "schema": "app"}
        assert len(reconcile(schema([moved]), schema([users()]))["matched"]) == 1

        a1 = {**users(), "key": "a.users", "schema": "a"}
        a2 = {**users(), "key": "b.users", "schema": "b"}
        cs = reconcile(schema([a1]), schema([a2, users()]))
        assert len(cs["matched"]) == 0
        assert sorted(kinds(cs)) == ["table_added", "table_added", "table_removed"]

    def test_matches_case_insensitively(self):
        local = {**users(), "key": "PUBLIC.USERS", "name": "USERS"}
        assert len(reconcile(schema([local]), schema([users()]))["matched"]) == 1

    def test_reports_a_table_comment_change(self):
        db = {**users(), "comment": "the people"}
        cs = reconcile(schema([users()]), schema([db]))
        assert cs["changes"] == [
            {"id": "table_comment_changed:public.users", "kind": "table_comment_changed",
             "tableKey": "public.users", "from": None, "to": "the people"},
        ]


class TestReconcileIgnoreComments:
    def test_reports_comment_differences_by_default_and_skips_them_on_request(self):
        a = users()
        a["comment"] = "mine"
        a["columns"][1]["comment"] = "mine too"
        b = users()
        b["comment"] = "theirs"
        b["columns"][1]["comment"] = "theirs too"
        assert sorted(c["kind"] for c in reconcile(schema([a]), schema([b]))["changes"]) == [
            "column_changed", "table_comment_changed",
        ]
        assert is_empty(reconcile(schema([a]), schema([b]), {"ignoreComments": True})) is True

    def test_still_reports_other_column_differences_when_comments_are_ignored(self):
        a = users()
        a["columns"][1]["comment"] = "x"
        b = users()
        b["columns"][1] = col("email", type="text", comment="y", nullable=False)
        [change] = reconcile(schema([a]), schema([b]), {"ignoreComments": True})["changes"]
        assert change["kind"] == "column_changed"
        if change["kind"] == "column_changed":
            assert "comment" not in [f["field"] for f in change["changes"]]


class TestReconcileLocallyRenamedColumns:
    def test_does_not_make_indexes_or_relationships_look_different(self):
        local = table("orders", [col("id", primaryKey=True), col("buyer_id", id="f2")])
        local["indexes"] = [{"name": "ix", "unique": False, "columns": ["buyer_id"]}]
        remote = table("orders", [col("id", primaryKey=True), col("user_id")])
        remote["indexes"] = [{"name": "ix", "unique": False, "columns": ["user_id"]}]
        a = schema([users(), local], [rel("fk", "orders", "buyer_id", "users")])
        b = schema([users(), remote], [rel("fk", "orders", "user_id", "users")])
        cs = reconcile(a, b, {"sourceKeys": {"columns": {"f2": "user_id"}}})
        assert [c["id"] for c in cs["changes"]] == []


class TestReconcileRenameHints:
    def test_offers_a_table_rename_when_a_table_disappears_and_a_look_alike_appears(self):
        old = table("customers", [
            col("id", primaryKey=True), col("email", type="varchar"), col("name", type="text"),
        ])
        renamed = table("clients", [
            col("id", primaryKey=True), col("email", type="varchar"), col("name", type="text"),
            col("vip", type="boolean"),
        ])
        cs = reconcile(schema([old]), schema([renamed]))
        assert len(cs["possibleRenames"]) == 1
        r = cs["possibleRenames"][0]
        assert match_object(r, {"entity": "table", "from": "public.customers", "to": "public.clients"})
        assert r["score"] == pytest.approx(0.75)
        # the renamed table's other differences are only relevant if the rename is accepted
        assert [c["id"] for c in r["followUps"]] == ["column_added:public.customers.vip"]
        # without accepting it, the honest reading is still one table gone, one new
        assert sorted(kinds(cs)) == ["table_added", "table_removed"]

    def test_does_not_guess_when_tables_are_not_alike(self):
        cs = reconcile(
            schema([table("a", [col("x"), col("y")])]),
            schema([table("b", [col("p", type="text"), col("q", type="text")])]),
        )
        assert cs["possibleRenames"] == []

    def test_pairs_each_table_with_at_most_one_look_alike(self):
        def mk(name):
            return table(name, [col("id"), col("a"), col("b")])

        cs = reconcile(schema([mk("old1"), mk("old2")]), schema([mk("new1")]))
        assert len(cs["possibleRenames"]) == 1

    def test_offers_a_column_rename_when_one_column_vanishes_and_one_of_the_same_type_appears(self):
        a = table("t", [col("id"), col("fullname", type="text")])
        b = table("t", [col("id"), col("full_name", type="text")])
        cs = reconcile(schema([a]), schema([b]))
        assert match_object(cs["possibleRenames"], [
            {"entity": "column", "tableKey": "public.t", "from": "fullname", "to": "full_name"},
        ])
        assert sorted(kinds(cs)) == ["column_added", "column_removed"]

    def test_does_not_guess_a_column_rename_when_several_columns_could_match(self):
        a = table("t", [col("a", type="text"), col("b", type="text")])
        b = table("t", [col("c", type="text"), col("d", type="text")])
        assert reconcile(schema([a]), schema([b]))["possibleRenames"] == []

    def test_does_not_offer_a_rename_across_different_types(self):
        a = table("t", [col("old", type="text")])
        b = table("t", [col("new", type="integer")])
        assert reconcile(schema([a]), schema([b]))["possibleRenames"] == []


class TestReconcileIndexes:
    def test_adds_and_removes_indexes_by_what_they_cover_not_by_name(self):
        a = users()
        a["indexes"] = [ix("old_name", ["email"], True), ix("gone", ["id", "email"])]
        b = users()
        b["indexes"] = [ix("new_name", ["email"], True), ix("fresh", ["email"])]
        cs = reconcile(schema([a]), schema([b]))
        assert sorted(c["id"] for c in cs["changes"]) == [
            "index_added:public.users.fresh", "index_removed:public.users.gone",
        ]

    def test_treats_uniqueness_as_part_of_the_index(self):
        a = users()
        a["indexes"] = [ix("i", ["email"], False)]
        b = users()
        b["indexes"] = [ix("i", ["email"], True)]
        assert sorted(kinds(reconcile(schema([a]), schema([b])))) == ["index_added", "index_removed"]

    def test_ignores_the_index_that_only_backs_the_primary_key(self):
        a = users()
        a["indexes"] = [ix("pk_users_id", ["id"], True)]
        b = users()
        b["indexes"] = [ix("users_pkey", ["id"], True)]
        assert is_empty(reconcile(schema([a]), schema([b]))) is True
        c = users()
        assert is_empty(reconcile(schema([a]), schema([c]))) is True


class TestReconcileRelationships:
    @staticmethod
    def orders():
        return table("orders", [col("id", primaryKey=True), col("user_id")])

    def test_adds_and_removes_relationships(self):
        with_fk = schema([users(), self.orders()], [rel("orders_user", "orders", "user_id", "users")])
        without = schema([users(), self.orders()])
        assert [c["kind"] for c in reconcile(without, with_fk)["changes"]] == ["relationship_added"]
        assert [c["kind"] for c in reconcile(with_fk, without)["changes"]] == ["relationship_removed"]

    def test_does_not_care_about_the_constraint_name_when_the_columns_agree(self):
        a = schema([users(), self.orders()], [rel("fk_a", "orders", "user_id", "users")])
        b = schema([users(), self.orders()], [rel("fk_b", "orders", "user_id", "users")])
        assert is_empty(reconcile(a, b)) is True

    def test_reports_a_relationship_that_kept_its_name_but_points_elsewhere_as_changed(self):
        a = schema(
            [users(), self.orders(), table("accounts", [col("id", primaryKey=True)])],
            [rel("fk", "orders", "user_id", "users")],
        )
        b = schema(
            [users(), self.orders(), table("accounts", [col("id", primaryKey=True)])],
            [rel("fk", "orders", "user_id", "accounts")],
        )
        cs = reconcile(a, b)
        assert [c["kind"] for c in cs["changes"]] == ["relationship_changed"]

    def test_gives_each_changed_relationship_its_own_id_when_they_share_a_table_and_a_name(self):
        def tables():
            return [
                users(),
                table("accounts", [col("id", primaryKey=True)]),
                table("orders", [col("id", primaryKey=True), col("user_id"), col("buyer_id")]),
            ]

        a = schema(tables(), [
            rel("fk", "orders", "user_id", "users"),
            rel("fk", "orders", "buyer_id", "users"),
        ])
        b = schema(tables(), [
            rel("fk", "orders", "user_id", "accounts"),
            rel("fk", "orders", "buyer_id", "accounts"),
        ])
        ids = [c["id"] for c in reconcile(a, b)["changes"]]
        assert len(ids) == 2
        assert len(set(ids)) == 2

    def test_does_not_list_relationships_of_tables_that_are_being_removed(self):
        a = schema([users(), self.orders()], [rel("fk", "orders", "user_id", "users")])
        b = schema([users()])
        assert kinds(reconcile(a, b)) == ["table_removed"]

    def test_lists_relationships_of_new_tables_so_they_can_be_created_with_them(self):
        a = schema([users()])
        b = schema([users(), self.orders()], [rel("fk", "orders", "user_id", "users")])
        assert sorted(kinds(reconcile(a, b))) == ["relationship_added", "table_added"]

    def test_follows_a_table_matched_under_a_different_name(self):
        local = {**users(), "key": "public.people", "name": "people", "id": "u"}
        ord_ = {**self.orders(), "id": "o"}
        a = schema([local, ord_], [{**rel("fk", "orders", "user_id", "people"), "id": "r1"}])
        b = schema([users(), self.orders()], [rel("fk", "orders", "user_id", "users")])
        assert is_empty(reconcile(a, b, {"sourceKeys": {"tables": {"u": "public.users"}}})) is True


class TestReconcileOutputShape:
    def test_is_deterministic_and_sorted_by_id_regardless_of_input_order(self):
        a = schema([table("z", [col("x")]), table("a", [col("x")]), users()])
        b = schema([users()])
        forward = [c["id"] for c in reconcile(a, b)["changes"]]
        reversed_ = [c["id"] for c in reconcile(schema(list(reversed(a["tables"]))), b)["changes"]]
        assert forward == reversed_
        assert forward == sorted(forward)

    def test_does_not_mutate_its_inputs(self):
        a = schema([users()])
        b = schema([users(), table("new", [col("x")])])
        before = json.dumps([a, b])
        reconcile(a, b)
        assert json.dumps([a, b]) == before


class TestMetadataToDescOnABigSchema:
    def test_converts_thousands_of_tables_without_reading_every_row_once_per_table(self):
        tables = 4000
        meta = {"tables": [], "columns": [], "pk_info": [], "indexes": [], "fk_info": []}
        for t in range(tables):
            table_name = f"t{t}"
            meta["tables"].append({"schema": "public", "table": table_name})
            for c in range(5):
                meta["columns"].append({
                    "schema": "public", "table": table_name, "name": f"c{c}", "type": "integer",
                    "ordinal_position": 5 - c,  # out of order on purpose
                    "nullable": True,
                })
            meta["pk_info"].append({"schema": "public", "table": table_name, "column": "c0"})
            meta["indexes"].append({
                "schema": "public", "table": table_name, "name": f"i{t}", "column": "c1", "unique": True,
                "column_position": 1,
            })
        started = time.perf_counter()
        desc = metadata_to_desc(meta)
        ms = (time.perf_counter() - started) * 1000
        assert len(desc["tables"]) == tables
        first = desc["tables"][0]
        assert [c["name"] for c in first["columns"]] == ["c4", "c3", "c2", "c1", "c0"]
        assert next((c for c in first["columns"] if c["name"] == "c0"), None)["primaryKey"] is True
        assert next((c for c in first["columns"] if c["name"] == "c1"), None)["unique"] is True
        assert first["indexes"] == [{"name": "i0", "unique": True, "columns": ["c1"]}]
        # 4000 tables x 20000 columns would be 80 million row reads the old way
        assert ms < 1000
