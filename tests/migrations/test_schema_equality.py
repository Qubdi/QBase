"""The SQLAlchemy models (tests/migrations/schema_models.py, not part of the server) against the database the drizzle migrations really leave: every migration in
the journal (the last one is read from it, so a new migration is compared at once) runs in a throwaway database, then tables, columns, constraints and indexes are compared with
`Base.metadata`, in both directions. Only schema `public` is looked at (drizzle's own `drizzle.__drizzle_migrations` is
ignored)."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from migration_runner import journal_tags, throwaway_db
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, PrimaryKeyConstraint, UniqueConstraint
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import UnaryExpression

from helpers import impl

# the newest migration of the journal the runner applies: a migration added later is compared with the models too
LAST_MIGRATION = journal_tags()[-1]
DIALECT = postgresql.dialect()

# what a model type compiles to -> the udt_name PostgreSQL reports for the column
UDT_NAMES = {
    "UUID": "uuid",
    "TEXT": "text",
    "TIMESTAMP WITH TIME ZONE": "timestamptz",
    "JSONB": "jsonb",
    "INTEGER": "int4",
    "BIGINT": "int8",
    "SMALLINT": "int2",
    "BOOLEAN": "bool",
}
DELETE_RULES = {"a": None, "r": "RESTRICT", "c": "CASCADE", "n": "SET NULL", "d": "SET DEFAULT"}


@pytest.fixture(scope="module")
def mig():
    with throwaway_db("qbase_schema_equality") as m:
        m.up_through(LAST_MIGRATION)
        yield m


@pytest.fixture(scope="module")
def metadata():
    return impl("schema_models").Base.metadata


def diff(label: str, in_db: set[Any], in_models: set[Any]) -> str:
    return (
        f"{label}: only in the database {sorted(in_db - in_models, key=str)}, "
        f"only in the models {sorted(in_models - in_db, key=str)}"
    )


def norm(text: str | None) -> str | None:
    """A default or an expression with PostgreSQL's spelling smoothed out: casts, parentheses, quotes, case, spaces,
    table prefixes. A quoted JSON literal compares as JSON (jsonb reorders keys and adds spaces)."""
    if text is None:
        return None
    t = text.strip()
    t = re.sub(r"::[a-z_ ]+(\[\])?$", "", t, flags=re.I)  # trailing cast of the whole literal
    if t.startswith("'") and t.endswith("'") and len(t) >= 2:
        body = t[1:-1].replace("''", "'")
        if body[:1] in "{[":
            try:
                return "json:" + json.dumps(json.loads(body), sort_keys=True)
            except ValueError:
                pass
        return "lit:" + body
    t = re.sub(r"::[a-z_]+", "", t, flags=re.I)
    t = t.replace('"', "")
    t = re.sub(r"\b[a-z_]+\.", "", t, flags=re.I)  # table prefix
    t = re.sub(r"[\s()]", "", t)
    return t.lower()


# -- the database -------------------------------------------------------------------------------------------------
def db_tables(mig) -> dict[str, bool]:
    """table name -> unlogged"""
    rows = mig.rows(
        "select c.relname, c.relpersistence from pg_class c join pg_namespace n on n.oid = c.relnamespace "
        "where n.nspname = 'public' and c.relkind in ('r', 'p')"
    )
    return {r["relname"]: r["relpersistence"] == "u" for r in rows}


def db_columns(mig) -> dict[tuple[str, str], dict[str, Any]]:
    rows = mig.rows(
        "select table_name, column_name, udt_name, is_nullable, column_default, is_identity, identity_generation, "
        "is_generated from information_schema.columns where table_schema = 'public'"
    )
    return {(r["table_name"], r["column_name"]): r for r in rows}


def db_constraints(mig) -> list[dict[str, Any]]:
    return mig.rows(
        "select c.conname, c.contype, t.relname as tbl, ft.relname as ftbl, c.confdeltype, "
        "pg_get_constraintdef(c.oid) as def, "
        "(select i.indnullsnotdistinct from pg_index i where i.indexrelid = c.conindid) as nulls_not_distinct, "
        "(select array_agg(a.attname::text order by k.ord) from unnest(c.conkey) with ordinality k(attnum, ord) "
        " join pg_attribute a on a.attrelid = c.conrelid and a.attnum = k.attnum) as cols, "
        "(select array_agg(a.attname::text order by k.ord) from unnest(c.confkey) with ordinality k(attnum, ord) "
        " join pg_attribute a on a.attrelid = c.confrelid and a.attnum = k.attnum) as fcols "
        "from pg_constraint c join pg_class t on t.oid = c.conrelid "
        "join pg_namespace n on n.oid = t.relnamespace left join pg_class ft on ft.oid = c.confrelid "
        "where n.nspname = 'public' and c.contype in ('p', 'u', 'f', 'c')"
    )


def db_indexes(mig) -> list[dict[str, Any]]:
    """Indexes that are not the support of a primary key or unique constraint."""
    return mig.rows(
        "select t.relname as tbl, ic.relname as idx, i.indisunique, "
        "array(select pg_get_indexdef(i.indexrelid, k, true) from generate_series(1, i.indnkeyatts::int) k "
        " order by k)::text[] as keys, i.indoption::int2[] as options, "
        "pg_get_expr(i.indpred, i.indrelid) as pred, am.amname "
        "from pg_index i join pg_class ic on ic.oid = i.indexrelid join pg_class t on t.oid = i.indrelid "
        "join pg_namespace n on n.oid = t.relnamespace join pg_am am on am.oid = ic.relam "
        "where n.nspname = 'public' and not exists ("
        " select 1 from pg_constraint c where c.conindid = i.indexrelid and c.contype in ('p', 'u'))"
    )


def check_body(definition: str) -> str:
    """The expression of a `CHECK (...)` as pg_get_constraintdef prints it; `x IN (...)` comes back as `x = ANY (ARRAY[...])`."""
    body = re.sub(r"^CHECK\s*", "", definition, flags=re.I).removesuffix(" NOT VALID")
    return re.sub(r"(\w+) = ANY \(+ARRAY\[(.*?)\]\)+(::\w+(\[\])?)?", r"\1 IN (\2)", body)


# -- the models ---------------------------------------------------------------------------------------------------
def model_type(col) -> str:
    if isinstance(col.type, ENUM):
        return col.type.name
    compiled = col.type.compile(dialect=DIALECT)
    return UDT_NAMES.get(compiled, compiled)


def model_constraints(metadata, kind: type) -> list[Any]:
    return [c for t in metadata.tables.values() for c in t.constraints if isinstance(c, kind)]


def model_index_key(expr: Any) -> tuple[str, bool, bool]:
    """(column or expression text, descending, nulls first) of one index key of a model."""
    desc = False
    nulls_first: bool | None = None
    while isinstance(expr, UnaryExpression):
        if expr.modifier is operators.desc_op:
            desc = True
        elif expr.modifier is operators.nulls_first_op:
            nulls_first = True
        elif expr.modifier is operators.nulls_last_op:
            nulls_first = False
        expr = expr.element
    if hasattr(expr, "name") and getattr(expr, "table", None) is not None and not hasattr(expr, "clauses"):
        name = expr.name
    else:
        name = expr.compile(dialect=DIALECT, compile_kwargs={"literal_binds": True}).string
    return (norm(name) or "", desc, desc if nulls_first is None else nulls_first)


def db_index_keys(row: dict[str, Any]) -> list[tuple[str, bool, bool]]:
    return [
        (norm(key) or "", bool(opt & 1), bool(opt & 2))
        for key, opt in zip(row["keys"], row["options"], strict=True)
    ]


# -- tests --------------------------------------------------------------------------------------------------------
class TestSchemaEquality:
    def test_the_same_tables(self, mig, metadata):
        in_db = set(db_tables(mig))
        in_models = set(metadata.tables)
        assert in_db == in_models, diff("tables", in_db, in_models)

    def test_unlogged_tables_match(self, mig, metadata):
        unlogged_db = {t for t, unlogged in db_tables(mig).items() if unlogged}
        unlogged_models = {t.name for t in metadata.tables.values() if "UNLOGGED" in t._prefixes}
        assert unlogged_db == unlogged_models, diff("unlogged tables", unlogged_db, unlogged_models)

    def test_the_same_enum_types_and_labels(self, mig, metadata):
        db = {
            r["typname"]: list(r["labels"])
            for r in mig.rows(
                "select t.typname, array_agg(e.enumlabel::text order by e.enumsortorder) as labels "
                "from pg_type t join pg_enum e on e.enumtypid = t.oid join pg_namespace n on n.oid = t.typnamespace "
                "where n.nspname = 'public' group by t.typname"
            )
        }
        models = {
            c.type.name: list(c.type.enums)
            for t in metadata.tables.values()
            for c in t.columns
            if isinstance(c.type, ENUM)
        }
        as_set = lambda d: {(k, tuple(v)) for k, v in d.items()}  # noqa: E731
        assert db == models, diff("enum types (name, labels)", as_set(db), as_set(models))

    def test_the_same_columns_in_every_table(self, mig, metadata):
        in_db = set(db_columns(mig))
        in_models = {(t.name, c.name) for t in metadata.tables.values() for c in t.columns}
        assert in_db == in_models, diff("columns (table, column)", in_db, in_models)

    def test_column_types(self, mig, metadata):
        db = db_columns(mig)
        wrong = [
            f"{t.name}.{c.name}: database {db[(t.name, c.name)]['udt_name']}, model {model_type(c)}"
            for t in metadata.tables.values()
            for c in t.columns
            if (t.name, c.name) in db and db[(t.name, c.name)]["udt_name"] != model_type(c)
        ]
        assert not wrong, wrong

    def test_column_nullability(self, mig, metadata):
        db = db_columns(mig)
        wrong = [
            f"{t.name}.{c.name}: database nullable={db[(t.name, c.name)]['is_nullable'] == 'YES'}, "
            f"model nullable={bool(c.nullable)}"
            for t in metadata.tables.values()
            for c in t.columns
            if (t.name, c.name) in db and (db[(t.name, c.name)]["is_nullable"] == "YES") != bool(c.nullable)
        ]
        assert not wrong, wrong

    def test_column_defaults(self, mig, metadata):
        db = db_columns(mig)
        wrong = []
        for t in metadata.tables.values():
            for c in t.columns:
                if (t.name, c.name) not in db:
                    continue
                row = db[(t.name, c.name)]
                # an identity column has no default expression (it is compared in test_identity_and_generated_columns)
                arg = getattr(c.server_default, "arg", None)
                model_default = getattr(arg, "text", arg)
                if norm(row["column_default"]) != norm(model_default):
                    wrong.append(f"{t.name}.{c.name}: database {row['column_default']!r}, model {model_default!r}")
        assert not wrong, wrong

    def test_identity_and_generated_columns(self, mig, metadata):
        db = db_columns(mig)
        wrong = []
        for t in metadata.tables.values():
            for c in t.columns:
                if (t.name, c.name) not in db:
                    continue
                row = db[(t.name, c.name)]
                db_identity = row["identity_generation"] if row["is_identity"] == "YES" else None
                model_identity = None if c.identity is None else ("ALWAYS" if c.identity.always else "BY DEFAULT")
                if db_identity != model_identity:
                    wrong.append(f"{t.name}.{c.name}: identity database {db_identity}, model {model_identity}")
                if row["is_generated"] != "NEVER" or c.computed is not None:
                    wrong.append(f"{t.name}.{c.name}: a generated column (database {row['is_generated']})")
        assert not wrong, wrong

    def test_primary_keys(self, mig, metadata):
        db = {(r["tbl"], r["conname"], tuple(r["cols"])) for r in db_constraints(mig) if r["contype"] == "p"}
        models = {
            (c.table.name, c.name, tuple(col.name for col in c.columns))
            for c in model_constraints(metadata, PrimaryKeyConstraint)
        }
        assert db == models, diff("primary keys (table, name, columns)", db, models)

    def test_unique_constraints(self, mig, metadata):
        db = {(r["tbl"], r["conname"], tuple(r["cols"])) for r in db_constraints(mig) if r["contype"] == "u"}
        models = {
            (c.table.name, c.name, tuple(col.name for col in c.columns))
            for c in model_constraints(metadata, UniqueConstraint)
        }
        assert db == models, diff("unique constraints (table, name, columns)", db, models)

    def test_foreign_keys(self, mig, metadata):
        db = {
            (r["tbl"], r["conname"], tuple(r["cols"]), r["ftbl"], tuple(r["fcols"]), DELETE_RULES[r["confdeltype"]])
            for r in db_constraints(mig)
            if r["contype"] == "f"
        }
        models = {
            (
                c.table.name,
                c.name,
                tuple(e.parent.name for e in c.elements),
                c.referred_table.name,
                tuple(e.column.name for e in c.elements),
                c.ondelete.upper() if c.ondelete else None,
            )
            for c in model_constraints(metadata, ForeignKeyConstraint)
        }
        assert db == models, diff("foreign keys (table, name, columns, referenced table, referenced columns, ondelete)", db, models)

    def test_check_constraints(self, mig, metadata):
        rows = [r for r in db_constraints(mig) if r["contype"] == "c"]
        db = {(r["tbl"], r["conname"]) for r in rows}
        models = {(c.table.name, c.name) for c in model_constraints(metadata, CheckConstraint)}
        assert db == models, diff("check constraints (table, name)", db, models)

    def test_check_constraint_expressions(self, mig, metadata):
        """The body of each CHECK, not only its name: pg_get_constraintdef against the model's expression."""
        in_db = {
            (r["tbl"], r["conname"]): norm(check_body(r["def"]))
            for r in db_constraints(mig)
            if r["contype"] == "c"
        }
        wrong = []
        for c in model_constraints(metadata, CheckConstraint):
            text = c.sqltext.compile(dialect=DIALECT, compile_kwargs={"literal_binds": True}).string
            if in_db.get((c.table.name, c.name)) != norm(text):
                wrong.append(f"{c.table.name}.{c.name}: database {in_db.get((c.table.name, c.name))!r}, model {norm(text)!r}")
        assert not wrong, wrong

    def test_unique_nulls_not_distinct(self, mig, metadata):
        db = {(r["tbl"], r["conname"]): bool(r["nulls_not_distinct"]) for r in db_constraints(mig) if r["contype"] == "u"}
        models = {
            (c.table.name, c.name): bool(c.dialect_options["postgresql"]["nulls_not_distinct"])
            for c in model_constraints(metadata, UniqueConstraint)
        }
        assert db == models, diff("unique constraints (table, name, NULLS NOT DISTINCT)", set(db.items()), set(models.items()))

    def test_the_same_indexes(self, mig, metadata):
        in_db = {(r["tbl"], r["idx"]) for r in db_indexes(mig)}
        in_models = {(t.name, i.name) for t in metadata.tables.values() for i in t.indexes}
        assert in_db == in_models, diff("indexes (table, name)", in_db, in_models)

    def test_index_columns_uniqueness_and_predicates(self, mig, metadata):
        models = {(t.name, i.name): i for t in metadata.tables.values() for i in t.indexes}
        wrong = []
        for row in db_indexes(mig):
            index = models.get((row["tbl"], row["idx"]))
            if index is None:
                continue  # reported by test_the_same_indexes
            name = f"{row['tbl']}.{row['idx']}"
            model_keys = [model_index_key(e) for e in index.expressions]
            if db_index_keys(row) != model_keys:
                wrong.append(f"{name}: keys database {db_index_keys(row)}, model {model_keys}")
            if bool(row["indisunique"]) != bool(index.unique):
                wrong.append(f"{name}: unique database {row['indisunique']}, model {bool(index.unique)}")
            where = index.dialect_options["postgresql"]["where"]
            model_pred = norm(where.text if where is not None else None)
            if norm(row["pred"]) != model_pred:
                wrong.append(f"{name}: predicate database {row['pred']!r}, model {model_pred!r}")
            if row["amname"] != "btree":
                wrong.append(f"{name}: access method {row['amname']}, the models only describe btree")
        assert not wrong, wrong
