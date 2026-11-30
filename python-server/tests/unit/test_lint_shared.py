"""Port of shared/__tests__/lint.test.ts (57 cases). White-box: qbase_shared.lint (module not built yet).

Contract for all qbase_shared ports (see test_reconcile_rename_pairing.py): functions are the TypeScript names in
snake_case (lint, normalize_config, summarize_findings, exceeds, format_finding, name_style, to_snake_case,
to_camel_case, is_plural_name, is_reserved_word); data is plain dicts/lists with the TypeScript keys unchanged
(camelCase: databaseType, sourceTableId, ruleId, ...); constants keep their names (RULES). `lint(input, config=None)`
returns a list of Finding dicts. A missing optional key is simply absent from the dict (undefined in TypeScript).
The CLI cases live in test_lint_cli.py and are not repeated here.
"""

from __future__ import annotations

import itertools
import json
import re

from helpers import impl

MOD = "qbase_shared.lint"


def lint(input, config=None):
    return impl(MOD).lint(input, config)


def normalize_config(raw):
    return impl(MOD).normalize_config(raw)


def summarize_findings(findings):
    return impl(MOD).summarize_findings(findings)


def exceeds(findings, threshold):
    return impl(MOD).exceeds(findings, threshold)


def format_finding(f):
    return impl(MOD).format_finding(f)


def name_style(name):
    return impl(MOD).name_style(name)


def to_snake_case(name):
    return impl(MOD).to_snake_case(name)


def to_camel_case(name):
    return impl(MOD).to_camel_case(name)


def is_plural_name(name):
    return impl(MOD).is_plural_name(name)


def is_reserved_word(name, dialect=""):
    return impl(MOD).is_reserved_word(name, dialect)


def rules():
    return impl(MOD).RULES


# --- a tiny diagram builder ---------------------------------------------------

_uid = itertools.count(1)


def _id(p: str) -> str:
    return f"{p}{next(_uid)}"


def tbl(name, fields, indexes=None, comments=None, isView=False, schema="public"):
    fs = []
    for f in fields:
        pk = f.get("pk", False)
        nullable = f.get("nullable")
        d = {
            "id": _id("f"),
            "name": f["name"],
            "type": {"name": f.get("type", "integer")},
            "primaryKey": pk,
            "unique": f.get("unique", False),
            "nullable": (not pk) if nullable is None else nullable,
        }
        if f.get("length"):
            d["characterMaximumLength"] = f["length"]
        fs.append(d)

    def fid(c):
        return next(f for f in fs if f["name"] == c)["id"]

    return {
        "id": _id("t"),
        "name": name,
        "schema": schema,
        "isView": isView,
        "comments": comments,
        "fields": fs,
        "indexes": [
            {
                "id": _id("i"),
                "name": ix["name"],
                "unique": ix.get("unique", False),
                "fieldIds": [fid(c) for c in ix["columns"]],
            }
            for ix in (indexes or [])
        ],
    }


def link(name, child, child_col, parent, parent_col="id"):
    # QBase: source is the referenced table, target holds the foreign key
    return {
        "id": _id("r"),
        "name": name,
        "sourceTableId": parent["id"],
        "targetTableId": child["id"],
        "sourceFieldId": next(f for f in parent["fields"] if f["name"] == parent_col)["id"],
        "targetFieldId": next(f for f in child["fields"] if f["name"] == child_col)["id"],
    }


def diagram(tables, relationships=None, databaseType="postgresql"):
    return {"databaseType": databaseType, "tables": tables, "relationships": relationships or []}


def only(findings, rule):
    return [f for f in findings if f["ruleId"] == rule]


def match_object(actual, expected):
    """toMatchObject: every expected key must match, recursively; extra keys in actual are fine"""
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(k in actual and match_object(actual[k], v) for k, v in expected.items())
    return actual == expected


def targets(findings, key):
    return [f["target"][key] for f in findings]


# a healthy baseline: every rule should stay quiet on it
def users():
    return tbl(
        "users",
        [{"name": "id", "pk": True}, {"name": "email", "type": "varchar", "length": "120", "nullable": False}],
        comments="People",
    )


def orders():
    return tbl(
        "orders",
        [{"name": "id", "pk": True}, {"name": "user_id", "nullable": False}],
        comments="Purchases",
        indexes=[{"name": "idx_orders_user_id", "columns": ["user_id"]}],
    )


def healthy():
    u = users()
    o = orders()
    return diagram([u, o], [link("orders_user", o, "user_id", u)])


class TestAHealthyDiagram:
    def test_produces_no_findings(self):
        assert lint(healthy()) == []

    def test_handles_empty_and_minimal_input(self):
        assert lint({}) == []
        assert lint({"tables": []}) == []
        assert lint(diagram([tbl("users", [{"name": "id", "pk": True}])])) == []


class TestTableWithoutPrimaryKey:
    def test_fails_for_a_table_with_no_primary_key(self):
        f = only(lint(diagram([tbl("logs", [{"name": "msg", "type": "text"}])])), "table-without-primary-key")
        assert len(f) == 1
        assert match_object(f[0], {"severity": "error", "target": {"type": "table", "tableName": "logs"}})

    def test_passes_with_a_primary_key_including_a_composite_one(self):
        t = tbl("items", [{"name": "a", "pk": True}, {"name": "b", "pk": True}])
        assert only(lint(diagram([t])), "table-without-primary-key") == []

    def test_does_not_ask_views_for_a_primary_key(self):
        v = tbl("v_users", [{"name": "id"}], isView=True)
        assert only(lint(diagram([v, users()])), "table-without-primary-key") == []


class TestForeignKeyWithoutIndex:
    @staticmethod
    def build(indexes, fk_unique=False):
        u = users()
        o = tbl("orders", [{"name": "id", "pk": True}, {"name": "user_id", "unique": fk_unique}],
                indexes=indexes, comments="x")
        return diagram([u, o], [link("fk", o, "user_id", u)])

    def test_fails_when_nothing_indexes_the_foreign_key_column_and_offers_to_add_the_index(self):
        f = only(lint(self.build([])), "foreign-key-without-index")
        assert len(f) == 1
        assert f[0]["severity"] == "warning"
        assert match_object(f[0]["fix"], {
            "action": "add_index", "tableName": "orders", "columnNames": ["user_id"],
            "indexName": "idx_orders_user_id",
        })
        assert len(f[0]["fix"]["columnIds"]) == 1

    def test_passes_with_an_index_that_starts_with_the_column(self):
        assert only(lint(self.build([{"name": "i", "columns": ["user_id"]}])), "foreign-key-without-index") == []

    def test_passes_when_the_foreign_key_is_the_start_of_a_composite_index_but_not_the_end_of_one(self):
        u = users()
        o = tbl("orders", [{"name": "id", "pk": True}, {"name": "user_id"}, {"name": "created"}],
                indexes=[{"name": "lead", "columns": ["user_id", "created"]}])
        assert only(lint(diagram([u, o], [link("fk", o, "user_id", u)])), "foreign-key-without-index") == []
        o2 = tbl("orders", [{"name": "id", "pk": True}, {"name": "user_id"}, {"name": "created"}],
                 indexes=[{"name": "tail", "columns": ["created", "user_id"]}])
        assert len(only(lint(diagram([u, o2], [link("fk", o2, "user_id", u)])), "foreign-key-without-index")) == 1

    def test_passes_when_the_column_is_the_primary_key_or_is_unique(self):
        u = users()
        profile = tbl("profiles", [{"name": "user_id", "pk": True}], comments="x")
        assert only(lint(diagram([u, profile], [link("fk", profile, "user_id", u)])),
                    "foreign-key-without-index") == []
        assert only(lint(self.build([], True)), "foreign-key-without-index") == []


class TestForeignKeyTypeMismatch:
    @staticmethod
    def build(child_type, parent_type="integer"):
        u = tbl("users", [{"name": "id", "pk": True, "type": parent_type}], comments="x")
        o = tbl("orders", [{"name": "id", "pk": True}, {"name": "user_id", "type": child_type}],
                comments="x", indexes=[{"name": "i", "columns": ["user_id"]}])
        return diagram([u, o], [link("fk", o, "user_id", u)])

    def test_fails_when_the_types_differ_and_offers_to_align_the_foreign_key_column(self):
        f = only(lint(self.build("bigint")), "foreign-key-type-mismatch")
        assert len(f) == 1
        assert f[0]["severity"] == "error"
        assert match_object(f[0]["fix"], {"action": "set_column_type", "columnName": "user_id", "typeName": "integer"})
        assert re.search(r"orders\.user_id is bigint but references users\.id which is integer", f[0]["message"])

    def test_passes_when_the_types_match_including_through_synonyms(self):
        assert only(lint(self.build("integer")), "foreign-key-type-mismatch") == []
        assert only(lint(self.build("int4", "integer")), "foreign-key-type-mismatch") == []
        assert only(lint(self.build("character varying", "varchar")), "foreign-key-type-mismatch") == []


class TestNullableInUniqueKey:
    def test_fails_for_a_nullable_column_in_a_unique_index_or_with_a_unique_flag(self):
        t = tbl(
            "users",
            [{"name": "id", "pk": True}, {"name": "email", "nullable": True}, {"name": "handle", "unique": True}],
            comments="x",
            indexes=[{"name": "uq_email", "unique": True, "columns": ["email"]}],
        )
        f = only(lint(diagram([t])), "nullable-in-unique-key")
        found = [x["target"] for x in f]
        # arrayContaining(objectContaining(...)): each expected is matched by some target
        assert any(match_object(x, {"columnName": "email"}) for x in found)
        assert any(match_object(x, {"columnName": "handle"}) for x in found)
        assert len(f) == 2

    def test_does_not_report_the_same_column_twice(self):
        t = tbl(
            "users",
            [{"name": "id", "pk": True}, {"name": "email", "unique": True}],
            comments="x",
            indexes=[{"name": "uq_email", "unique": True, "columns": ["email"]}],
        )
        assert len(only(lint(diagram([t])), "nullable-in-unique-key")) == 1

    def test_passes_for_not_null_columns_primary_keys_and_non_unique_indexes(self):
        t = tbl(
            "users",
            [{"name": "id", "pk": True, "unique": True}, {"name": "email", "nullable": False}, {"name": "nick"}],
            comments="x",
            indexes=[
                {"name": "uq", "unique": True, "columns": ["email"]},
                {"name": "plain", "columns": ["nick"]},
            ],
        )
        assert only(lint(diagram([t])), "nullable-in-unique-key") == []


class TestDuplicateIndexAndOverlappingIndex:
    @staticmethod
    def base(indexes):
        return diagram([tbl("users", [{"name": "id", "pk": True}, {"name": "a"}, {"name": "b"}],
                            comments="x", indexes=indexes)])

    def test_flags_an_index_that_duplicates_another_with_a_safe_removal_fix(self):
        f = only(lint(self.base([{"name": "i1", "columns": ["a"]}, {"name": "i2", "columns": ["a"]}])),
                 "duplicate-index")
        assert len(f) == 1
        assert match_object(f[0]["target"], {"indexName": "i2"})
        assert match_object(f[0]["fix"], {"action": "remove_index", "indexName": "i2"})

    def test_flags_a_non_unique_index_that_repeats_the_primary_key(self):
        f = only(lint(self.base([{"name": "again", "columns": ["id"]}])), "duplicate-index")
        assert len(f) == 1
        assert re.search(r"primary key", f[0]["message"])

    def test_flags_a_non_unique_copy_of_a_unique_index_but_never_the_unique_one(self):
        f = only(lint(self.base([{"name": "uq", "unique": True, "columns": ["a"]},
                                 {"name": "plain", "columns": ["a"]}])), "duplicate-index")
        assert targets(f, "indexName") == ["plain"]

    def test_flags_an_index_that_is_only_the_start_of_a_longer_one(self):
        f = only(lint(self.base([{"name": "short", "columns": ["a"]}, {"name": "long", "columns": ["a", "b"]}])),
                 "overlapping-index")
        assert len(f) == 1
        assert match_object(f[0], {"severity": "info", "target": {"indexName": "short"},
                                   "fix": {"action": "remove_index"}})

    def test_does_not_call_different_indexes_duplicates_or_overlaps(self):
        f = lint(self.base([
            {"name": "i1", "columns": ["a"]},
            {"name": "i2", "columns": ["b"]},
            {"name": "i3", "columns": ["b", "a"]},
            {"name": "uq", "unique": True, "columns": ["a", "b"]},
        ]))
        assert only(f, "duplicate-index") == []
        # i1 (a) is not a prefix of i3 (b, a) nor uq? uq is unique and (a,b) starts with a: i1 is covered
        assert targets(only(f, "overlapping-index"), "indexName") == ["i1", "i2"]

    def test_passes_with_a_clean_set_of_indexes(self):
        f = lint(self.base([{"name": "i1", "columns": ["a"]}, {"name": "i2", "columns": ["b"]}]))
        assert only(f, "duplicate-index") == []
        assert only(f, "overlapping-index") == []

    def test_treats_an_index_that_is_a_prefix_of_the_composite_primary_key_as_overlapping(self):
        t = tbl("items", [{"name": "order_id", "pk": True}, {"name": "line", "pk": True}],
                comments="x", indexes=[{"name": "lead", "columns": ["order_id"]}])
        assert len(only(lint(diagram([t])), "overlapping-index")) == 1


class TestNamingCase:
    def test_fails_when_snake_case_and_camel_case_are_mixed_flagging_the_minority_with_a_rename_fix(self):
        t = tbl("user_accounts",
                [{"name": "id", "pk": True}, {"name": "first_name"}, {"name": "last_name"}, {"name": "createdAt"}],
                comments="x")
        f = only(lint(diagram([t])), "naming-case")
        assert len(f) == 1
        assert match_object(f[0], {"severity": "warning", "target": {"columnName": "createdAt"},
                                   "fix": {"action": "rename_column", "to": "created_at"}})

    def test_flags_the_other_side_when_camel_case_is_the_majority(self):
        t = tbl("userAccounts",
                [{"name": "id", "pk": True}, {"name": "firstName"}, {"name": "lastName"}, {"name": "created_at"}],
                comments="x")
        f = only(lint(diagram([t])), "naming-case")
        assert [x["fix"]["to"] for x in f] == ["createdAt"]

    def test_flags_table_names_too(self):
        a = tbl("user_accounts", [{"name": "id", "pk": True}], comments="x")
        b = tbl("orderItems", [{"name": "id", "pk": True}], comments="x")
        c = tbl("audit_logs", [{"name": "id", "pk": True}], comments="x")
        f = only(lint(diagram([a, b, c])), "naming-case")
        assert len(f) == 1
        assert match_object(f[0]["fix"], {"action": "rename_table", "tableName": "orderItems", "to": "order_items"})

    def test_passes_for_a_consistent_style_and_ignores_single_word_names(self):
        t = tbl("user_accounts", [{"name": "id", "pk": True}, {"name": "email"}, {"name": "first_name"}],
                comments="x")
        assert only(lint(diagram([t])), "naming-case") == []
        c = tbl("userAccounts", [{"name": "id", "pk": True}, {"name": "email"}, {"name": "firstName"}],
                comments="x")
        assert only(lint(diagram([c])), "naming-case") == []

    def test_lets_the_configured_style_win_even_in_a_consistent_diagram(self):
        t = tbl("userAccounts", [{"name": "id", "pk": True}, {"name": "firstName"}], comments="x")
        f = only(lint(diagram([t]), {"naming": {"style": "snake_case"}}), "naming-case")
        assert sorted(x["fix"]["to"] for x in f) == ["first_name", "user_accounts"]
        assert only(lint(diagram([t]), {"naming": {"style": "camelCase"}}), "naming-case") == []


class TestNamingPlural:
    @staticmethod
    def tables(names):
        return diagram([tbl(n, [{"name": "id", "pk": True}], comments="x") for n in names])

    def test_fails_when_singular_and_plural_table_names_are_mixed_flagging_the_minority(self):
        f = only(lint(self.tables(["users", "orders", "invoice"])), "naming-plural")
        assert len(f) == 1
        assert match_object(f[0], {"severity": "info", "target": {"tableName": "invoice"}})

    def test_passes_when_every_name_is_plural_or_every_name_is_singular(self):
        assert only(lint(self.tables(["users", "orders"])), "naming-plural") == []
        assert only(lint(self.tables(["user", "order"])), "naming-plural") == []

    def test_is_not_fooled_by_words_that_end_in_s_but_are_singular(self):
        got = only(lint(self.tables(["users", "orders", "status", "address"])), "naming-plural")
        assert sorted(targets(got, "tableName")) == ["address", "status"]
        assert only(lint(self.tables(["status", "address", "class"])), "naming-plural") == []

    def test_can_be_forced_one_way_or_switched_off(self):
        assert len(only(lint(self.tables(["user", "order"]), {"naming": {"tables": "plural"}}), "naming-plural")) == 2
        assert len(only(lint(self.tables(["users", "orders"]), {"naming": {"tables": "singular"}}),
                        "naming-plural")) == 2
        assert only(lint(self.tables(["users", "invoice"]), {"naming": {"tables": "any"}}), "naming-plural") == []

    def test_reads_the_last_word_of_compound_names(self):
        got = only(lint(self.tables(["order_items", "user_accounts", "audit_log"])), "naming-plural")
        assert targets(got, "tableName") == ["audit_log"]


class TestReservedWord:
    def test_fails_for_reserved_table_and_column_names(self):
        t = tbl("order", [{"name": "id", "pk": True}, {"name": "group"}, {"name": "user"}], comments="x")
        f = only(lint(diagram([t])), "reserved-word")
        assert sorted(x["id"] for x in f) == [
            "reserved-word:public.order",
            "reserved-word:public.order.group",
            "reserved-word:public.order.user",
        ]
        assert f[0]["severity"] == "warning"

    def test_passes_for_ordinary_names_and_is_case_insensitive(self):
        assert only(lint(diagram([tbl("orders", [{"name": "id", "pk": True}, {"name": "name"}], comments="x")])),
                    "reserved-word") == []
        assert len(only(lint(diagram([tbl("t", [{"name": "SELECT", "pk": True}], comments="x")])),
                        "reserved-word")) == 1

    def test_knows_dialect_specific_words(self):
        def t():
            return tbl("t", [{"name": "id", "pk": True}, {"name": "rank"}], comments="x")

        assert len(only(lint(diagram([t()], [], "mysql")), "reserved-word")) == 1
        assert only(lint(diagram([t()], [], "postgresql")), "reserved-word") == []
        assert is_reserved_word("identity", "sql_server") is True
        assert is_reserved_word("identity", "postgresql") is False

    def test_does_not_read_dialect_lists_off_the_object_prototype(self):
        # JS prototype keys have no Python equivalent; the intent (unknown dialect names are plain misses) is kept
        for dialect in ["constructor", "__proto__", "toString", "hasOwnProperty"]:
            is_reserved_word("users", dialect)  # must not raise
            assert is_reserved_word("users", dialect) is False
            assert is_reserved_word("select", dialect) is True
            assert only(
                lint(diagram([tbl("t", [{"name": "id", "pk": True}], comments="x")], [], dialect)),
                "reserved-word",
            ) == []


class TestOrphanTable:
    def test_fails_for_a_table_with_no_relationships_when_others_exist(self):
        f = only(lint(diagram([users(), tbl("lonely", [{"name": "id", "pk": True}], comments="x")])),
                 "orphan-table")
        assert sorted(targets(f, "tableName")) == ["lonely", "users"]

    def test_passes_for_related_tables_and_for_a_diagram_with_a_single_table(self):
        assert only(lint(healthy()), "orphan-table") == []
        assert only(lint(diagram([users()])), "orphan-table") == []

    def test_counts_a_table_that_is_only_referenced_or_only_references_as_connected(self):
        u = users()
        o = orders()
        found = only(lint(diagram([u, o], [link("fk", o, "user_id", u)])), "orphan-table")
        assert found == []


class TestMissingTableDescriptionOffByDefault:
    def test_is_silent_by_default(self):
        assert only(lint(diagram([tbl("users", [{"name": "id", "pk": True}])])), "missing-table-description") == []

    def test_fails_once_enabled_for_a_table_without_a_description(self):
        cfg = {"rules": {"missing-table-description": {"enabled": True}}}
        f = only(lint(diagram([tbl("users", [{"name": "id", "pk": True}])]), cfg), "missing-table-description")
        assert len(f) == 1
        assert f[0]["severity"] == "info"

    def test_passes_when_the_table_is_described(self):
        cfg = {"rules": {"missing-table-description": {"enabled": True}}}
        assert only(
            lint(diagram([tbl("users", [{"name": "id", "pk": True}], comments="People")]), cfg),
            "missing-table-description",
        ) == []


class TestVarcharWithoutLength:
    @staticmethod
    def build(db_type, type="varchar", length=None):
        return diagram(
            [tbl("users", [{"name": "id", "pk": True}, {"name": "email", "type": type, "length": length}],
                 comments="x")],
            [],
            db_type,
        )

    def test_fails_on_sql_server_and_mysql_when_varchar_has_no_length_and_offers_a_length(self):
        for db in ["sql_server", "mysql", "mariadb"]:
            f = only(lint(self.build(db)), "varchar-without-length")
            assert len(f) == 1, db
            assert match_object(f[0], {"severity": "error", "fix": {"action": "set_column_length", "length": "255"}})
        assert len(only(lint(self.build("sql_server", "nvarchar")), "varchar-without-length")) == 1

    def test_passes_when_a_length_or_max_is_given(self):
        assert only(lint(self.build("sql_server", "varchar", "120")), "varchar-without-length") == []
        assert only(lint(self.build("sql_server", "varchar", "max")), "varchar-without-length") == []

    def test_does_not_apply_where_the_dialect_does_not_need_a_length(self):
        assert only(lint(self.build("postgresql")), "varchar-without-length") == []
        assert only(lint(self.build("sqlite")), "varchar-without-length") == []


class TestConfiguration:
    @staticmethod
    def no_pk():
        return diagram([tbl("logs", [{"name": "msg"}])])

    def test_can_disable_a_rule(self):
        assert only(
            lint(self.no_pk(), {"rules": {"table-without-primary-key": {"enabled": False}}}),
            "table-without-primary-key",
        ) == []

    def test_can_change_a_rule_severity(self):
        f = only(
            lint(self.no_pk(), {"rules": {"table-without-primary-key": {"severity": "info"}}}),
            "table-without-primary-key",
        )
        assert f[0]["severity"] == "info"

    def test_leaves_other_rules_alone(self):
        cfg = {"rules": {"orphan-table": {"enabled": False}}}
        assert len(only(lint(self.no_pk(), cfg), "table-without-primary-key")) == 1

    def test_normalize_config_keeps_good_values_and_drops_junk(self):
        assert normalize_config(None) == {}
        assert normalize_config("x") == {}
        cleaned = normalize_config({
            "rules": {
                "orphan-table": {"enabled": False, "severity": "error"},
                "nope": {"enabled": False},
                "duplicate-index": {"enabled": "yes", "severity": "loud"},
            },
            "naming": {"style": "snake_case", "tables": "weird"},
        })
        assert cleaned == {
            "rules": {
                "orphan-table": {"enabled": False, "severity": "error"},
                "duplicate-index": {},
            },
            "naming": {"style": "snake_case"},
        }

    def test_lists_every_rule_with_title_description_and_defaults_one_per_id(self):
        r = rules()
        assert len({x["id"] for x in r}) == len(r)
        for x in r:
            assert len(x["title"]) > 3
            assert len(x["description"]) > 10
        assert [x["id"] for x in r if not x["defaultEnabled"]] == ["missing-table-description"]


class TestResults:
    @staticmethod
    def messy():
        return diagram([
            tbl("Order", [{"name": "x"}]),
            tbl("users", [{"name": "id", "pk": True}], comments="x"),
        ])

    def test_are_sorted_most_serious_first_then_by_id_and_are_stable(self):
        a = lint(self.messy())
        b = lint(self.messy())
        # ids differ only in generated ids, which findings do not use
        assert [f["id"] for f in a] == [f["id"] for f in b]
        order = {"error": 0, "warning": 1, "info": 2}
        ranks = [order[f["severity"]] for f in a]
        assert ranks == sorted(ranks)

    def test_summarize_counts_severities(self):
        s = summarize_findings(lint(self.messy()))
        assert s["total"] == s["error"] + s["warning"] + s["info"]
        assert s["error"] > 0

    def test_exceeds_drives_the_exit_code(self):
        f = lint(self.messy())
        assert exceeds(f, "error") is True
        assert exceeds([], "info") is False
        info_only = lint(diagram([
            tbl("users", [{"name": "id", "pk": True}], comments="x"),
            tbl("orders", [{"name": "id", "pk": True}], comments="x"),
        ]))
        assert exceeds(info_only, "error") is False
        assert exceeds(info_only, "warning") is False
        assert exceeds(info_only, "info") is True

    def test_formats_a_finding_on_one_line(self):
        line = format_finding(lint(diagram([tbl("logs", [{"name": "msg"}])]))[0])
        assert re.fullmatch(r"ERROR\s+table-without-primary-key\s+Table logs has no primary key\.", line)

    def test_does_not_mutate_its_input(self):
        d = self.messy()
        before = json.dumps(d)
        lint(d)
        assert json.dumps(d) == before


class TestNameHelpers:
    def test_classifies_name_styles(self):
        assert name_style("first_name") == "snake"
        assert name_style("firstName") == "camel"
        assert name_style("users") == "neutral"
        assert name_style("FirstName") == "neutral"
        assert name_style("_private") == "neutral"
        assert name_style("ID") == "neutral"

    def test_converts_between_styles(self):
        assert to_snake_case("createdAt") == "created_at"
        assert to_snake_case("Order Items") == "order_items"
        assert to_snake_case("already_snake") == "already_snake"
        assert to_camel_case("created_at") == "createdAt"
        assert to_camel_case("order_items") == "orderItems"
        assert to_camel_case("plain") == "plain"

    def test_guesses_plurals_sensibly(self):
        for p in ["users", "orders", "categories", "boxes", "people", "order_items"]:
            assert is_plural_name(p) is True, p
        for s in ["user", "order", "status", "address", "class", "process", "audit_log", "analysis", "bus"]:
            assert is_plural_name(s) is False, s
