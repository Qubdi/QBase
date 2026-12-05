"""Port of web/shared/lint.ts: the lint rules over a diagram, the names helpers and the reporting the CLI and the server
use. Data is plain dicts and lists with the TypeScript keys; the constants below are copied from the TypeScript."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from qbase.shared.js import WHITESPACE, locale_key, lower, trim
from qbase.shared.schema_desc import canonical_type, diagram_to_desc

Finding = dict[str, Any]
LintConfig = dict[str, Any]

RULES: list[dict[str, Any]] = [
    {
        "id": "table-without-primary-key",
        "title": "Table without a primary key",
        "description": "Every table should have a primary key.",
        "defaultSeverity": "error",
        "defaultEnabled": True,
    },
    {
        "id": "foreign-key-without-index",
        "title": "Foreign key without an index",
        "description": "Joins and deletes on the parent are slow without an index on the foreign key column.",
        "defaultSeverity": "warning",
        "defaultEnabled": True,
    },
    {
        "id": "foreign-key-type-mismatch",
        "title": "Foreign key type differs from the referenced column",
        "description": "The two columns of a relationship should have the same type.",
        "defaultSeverity": "error",
        "defaultEnabled": True,
    },
    {
        "id": "nullable-in-unique-key",
        "title": "Nullable column in a unique key",
        "description": "Most databases allow many NULLs in a unique key, so it does not enforce what it seems to.",
        "defaultSeverity": "warning",
        "defaultEnabled": True,
    },
    {
        "id": "duplicate-index",
        "title": "Duplicate index",
        "description": "Two indexes on the same columns, or an index repeating the primary key.",
        "defaultSeverity": "warning",
        "defaultEnabled": True,
    },
    {
        "id": "overlapping-index",
        "title": "Overlapping index",
        "description": "An index that is only the beginning of another index adds write cost for no benefit.",
        "defaultSeverity": "info",
        "defaultEnabled": True,
    },
    {
        "id": "naming-case",
        "title": "Inconsistent name style",
        "description": "Mixing snake_case and camelCase.",
        "defaultSeverity": "warning",
        "defaultEnabled": True,
    },
    {
        "id": "naming-plural",
        "title": "Inconsistent table name number",
        "description": "Mixing singular and plural table names.",
        "defaultSeverity": "info",
        "defaultEnabled": True,
    },
    {
        "id": "reserved-word",
        "title": "Reserved word as a name",
        "description": "Names that are SQL reserved words need quoting everywhere.",
        "defaultSeverity": "warning",
        "defaultEnabled": True,
    },
    {
        "id": "orphan-table",
        "title": "Table without relationships",
        "description": "A table nothing references and that references nothing.",
        "defaultSeverity": "info",
        "defaultEnabled": True,
    },
    {
        "id": "missing-table-description",
        "title": "Table without a description",
        "description": "Document what each table is for.",
        "defaultSeverity": "info",
        "defaultEnabled": False,
    },
    {
        "id": "varchar-without-length",
        "title": "varchar without a length",
        "description": "On SQL Server a bare varchar is one character; MySQL and MariaDB reject it.",
        "defaultSeverity": "error",
        "defaultEnabled": True,
    },
]

MESSAGES: dict[str, str] = {
    "noPrimaryKey": "Table {{table}} has no primary key.",
    "orphanTable": "Table {{table}} has no relationships.",
    "noDescription": "Table {{table}} has no description.",
    "reservedTable": 'Table name "{{table}}" is a reserved word.',
    "reservedColumn": 'Column "{{table}}.{{column}}" is a reserved word.',
    "varcharNoLength": "Column {{table}}.{{column}} is {{type}} without a length.",
    "nullableInUniqueIndex": "Column {{table}}.{{column}} is nullable but part of unique index {{index}}.",
    "nullableUnique": "Column {{table}}.{{column}} is nullable but unique.",
    "indexRepeatsPk": "Index {{index}} on {{table}} repeats the primary key.",
    "indexDuplicate": "Index {{index}} on {{table}} duplicates {{other}}.",
    "indexCovered": "Index {{index}} on {{table}} is already covered by {{other}}.",
    "indexCoveredByPk": "Index {{index}} on {{table}} is already covered by the primary key.",
    "fkTypeMismatch": "{{from}}.{{column}} is {{type}} but references {{to}}.{{toColumn}} which is {{toType}}.",
    "fkNoIndex": "Foreign key {{from}}({{columns}}) → {{to}} has no index.",
    "tableCase": 'Table "{{name}}" is not {{style}}.',
    "columnCase": 'Column "{{table}}.{{name}}" is not {{style}}.',
    "tableSingular": 'Table "{{table}}" is singular but most tables are plural.',
    "tablePlural": 'Table "{{table}}" is plural but most tables are singular.',
}

_RESERVED = {
    "add",
    "all",
    "alter",
    "and",
    "any",
    "as",
    "asc",
    "authorization",
    "backup",
    "begin",
    "between",
    "by",
    "cascade",
    "case",
    "check",
    "column",
    "commit",
    "constraint",
    "create",
    "cross",
    "current_date",
    "current_time",
    "current_timestamp",
    "current_user",
    "database",
    "default",
    "delete",
    "desc",
    "distinct",
    "drop",
    "else",
    "end",
    "exec",
    "exists",
    "foreign",
    "from",
    "full",
    "grant",
    "group",
    "having",
    "in",
    "index",
    "inner",
    "insert",
    "intersect",
    "into",
    "is",
    "join",
    "key",
    "left",
    "like",
    "limit",
    "not",
    "null",
    "of",
    "offset",
    "on",
    "or",
    "order",
    "outer",
    "primary",
    "references",
    "revoke",
    "right",
    "rollback",
    "rows",
    "select",
    "session_user",
    "set",
    "some",
    "table",
    "then",
    "to",
    "top",
    "transaction",
    "trigger",
    "union",
    "unique",
    "update",
    "user",
    "using",
    "values",
    "view",
    "when",
    "where",
    "with",
}

_DIALECT_RESERVED = {
    "sql_server": ["identity", "public", "plan", "file", "percent", "proc", "procedure", "pivot", "open", "schema"],
    "mysql": ["rank", "groups", "function", "lateral", "range", "system", "schema", "both", "explain"],
    "mariadb": ["rank", "function", "range", "schema", "both", "explain"],
    "postgresql": [
        "analyse",
        "analyze",
        "array",
        "both",
        "collate",
        "do",
        "leading",
        "localtime",
        "only",
        "placing",
        "returning",
        "symmetric",
        "trailing",
        "variadic",
        "window",
    ],
    "oracle": ["comment", "level", "mode", "number", "resource", "size", "start", "uid", "rowid", "rownum"],
}

_NOT_PLURAL = frozenset(
    {
        "access",
        "address",
        "alias",
        "analysis",
        "atlas",
        "axis",
        "basis",
        "bias",
        "bus",
        "business",
        "campus",
        "canvas",
        "chaos",
        "class",
        "crisis",
        "focus",
        "gas",
        "glass",
        "lens",
        "loss",
        "mass",
        "news",
        "pass",
        "plus",
        "process",
        "progress",
        "series",
        "species",
        "status",
        "thesis",
        "virus",
    }
)

_ALWAYS_PLURAL = frozenset({"women", "children", "people", "data", "men"})

_SPACE_OR_DASH = re.compile("[" + re.escape(WHITESPACE) + "-]+")
_MESSAGE_ARG = re.compile(r"\{\{(\w+)\}\}", re.ASCII)
_SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


def _rule(rule_id: str) -> dict[str, Any]:
    return next(r for r in RULES if r["id"] == rule_id)


def is_reserved_word(name: str, dialect: str = "") -> bool:
    low = name.lower()
    # `databaseType` comes from the diagram, so "constructor" or "__proto__" must not reach anything but the table
    return low in _RESERVED or low in _DIALECT_RESERVED.get(dialect, [])


def name_style(name: str) -> str:
    """snake_case and camelCase are only decisive when the name shows them."""
    if "_" in re.sub(r"^_+|_+\Z", "", name):
        return "neutral" if re.search("[A-Z]", name) else "snake"
    if re.fullmatch(r"[a-z][a-z0-9]*([A-Z][a-z0-9]*)+", name):
        return "camel"
    return "neutral"


def to_snake_case(name: str) -> str:
    out = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return _SPACE_OR_DASH.sub("_", out).lower()


def _capitalize(word: str) -> str:
    # charAt(0) is one UTF-16 unit: a letter outside the BMP is left alone
    return word if ord(word[0]) > 0xFFFF else word[0].upper() + word[1:]


def to_camel_case(name: str) -> str:
    parts = [p for p in to_snake_case(name).split("_") if p]
    return "".join(p if i == 0 else _capitalize(p) for i, p in enumerate(parts))


def is_plural_name(name: str) -> bool:
    """Last word of a table name decides whether it reads as plural. Heuristic, on purpose."""
    words = [w for w in to_snake_case(name).split("_") if w]
    last = words[-1] if words else ""
    if last in _ALWAYS_PLURAL:
        return True
    if last in _NOT_PLURAL:
        return False
    if last.endswith(("ss", "us", "is")):
        return False
    return last.endswith("s")


def _bare(t: str) -> str:
    return t.split(".")[-1]


def _find_column(table: dict[str, Any] | None, name: str) -> dict[str, Any] | None:
    if table is None:
        return None
    low = name.lower()
    return next((c for c in table["columns"] if c["name"].lower() == low), None)


def _put(target: dict[str, Any], **values: Any) -> dict[str, Any]:
    """Keys whose value is None are left out, as the TypeScript leaves out what is undefined."""
    target.update({k: v for k, v in values.items() if v is not None})
    return target


def _table_target(t: dict[str, Any]) -> dict[str, Any]:
    return _put({"type": "table"}, tableId=t.get("id"), tableName=t["name"])


def _column_target(t: dict[str, Any], c: dict[str, Any]) -> dict[str, Any]:
    return _put(
        {"type": "column"}, tableId=t.get("id"), tableName=t["name"], columnId=c.get("id"), columnName=c["name"]
    )


Emit = Callable[..., None]


def lint(input: dict[str, Any], config: LintConfig | None = None) -> list[Finding]:
    config = config or {}
    desc = diagram_to_desc(input)
    dialect = input.get("databaseType") or ""
    findings: list[Finding] = []

    def settings(rule_id: str) -> tuple[bool, str]:
        info = _rule(rule_id)
        set_ = (config.get("rules") or {}).get(rule_id) or {}
        enabled = set_.get("enabled")
        severity = set_.get("severity")
        return (
            info["defaultEnabled"] if enabled is None else enabled,
            info["defaultSeverity"] if severity is None else severity,
        )

    def emit(
        rule_id: str,
        key: str,
        target: dict[str, Any],
        key_name: str,
        args: dict[str, str],
        fix: dict[str, Any] | None = None,
    ) -> None:
        enabled, severity = settings(rule_id)
        if not enabled:
            return
        message = _MESSAGE_ARG.sub(lambda m: args.get(m.group(1), ""), MESSAGES[key_name])
        finding: Finding = {
            "id": f"{rule_id}:{key}",
            "ruleId": rule_id,
            "severity": severity,
            "target": target,
            "message": message,
            "messageKey": key_name,
            "messageArgs": args,
        }
        if fix is not None:
            finding["fix"] = fix
        findings.append(finding)

    real = [t for t in desc["tables"] if not t["isView"]]
    by_key = {t["key"]: t for t in desc["tables"]}
    linked: set[str] = set()
    for r in desc["relationships"]:
        linked.add(r["fromTable"])
        linked.add(r["toTable"])

    for t in real:
        _table_rules(t, desc, linked, dialect, emit)
    _relationship_rules(desc, by_key, emit)
    _naming_rules(desc, config, emit)

    return sorted(findings, key=lambda f: (_SEVERITY_ORDER[f["severity"]], locale_key(f["id"])))


def _table_rules(t: dict[str, Any], desc: dict[str, Any], linked: set[str], dialect: str, emit: Emit) -> None:
    if not any(c["primaryKey"] for c in t["columns"]):
        emit("table-without-primary-key", t["key"], _table_target(t), "noPrimaryKey", {"table": t["name"]})
    if len(desc["tables"]) > 1 and t["key"] not in linked:
        emit("orphan-table", t["key"], _table_target(t), "orphanTable", {"table": t["name"]})
    if not t["comment"]:
        emit("missing-table-description", t["key"], _table_target(t), "noDescription", {"table": t["name"]})

    # reserved words (tables and columns)
    if is_reserved_word(t["name"], dialect):
        emit("reserved-word", t["key"], _table_target(t), "reservedTable", {"table": t["name"]})
    for c in t["columns"]:
        if is_reserved_word(c["name"], dialect):
            emit(
                "reserved-word",
                f"{t['key']}.{c['name']}",
                _column_target(t, c),
                "reservedColumn",
                {"table": t["name"], "column": c["name"]},
            )

    # varchar without length
    if dialect in ("sql_server", "mysql", "mariadb"):
        for c in t["columns"]:
            if re.fullmatch(r"varchar|nvarchar|varbinary", c["type"]) and not c["length"]:
                emit(
                    "varchar-without-length",
                    f"{t['key']}.{c['name']}",
                    _column_target(t, c),
                    "varcharNoLength",
                    {"table": t["name"], "column": c["name"], "type": c["type"]},
                    _put(
                        {"action": "set_column_length"},
                        tableId=t.get("id"),
                        tableName=t["name"],
                        columnId=c.get("id"),
                        columnName=c["name"],
                        length="255",
                    ),
                )

    # nullable columns in unique keys
    seen: set[str] = set()
    for ix in (i for i in t["indexes"] if i["unique"]):
        for col_name in ix["columns"]:
            c = _find_column(t, col_name)
            if c and c["nullable"] and not c["primaryKey"] and c["name"] not in seen:
                seen.add(c["name"])
                emit(
                    "nullable-in-unique-key",
                    f"{t['key']}.{c['name']}",
                    _column_target(t, c),
                    "nullableInUniqueIndex",
                    {"table": t["name"], "column": c["name"], "index": ix["name"]},
                )
    for c in t["columns"]:
        if c["unique"] and c["nullable"] and not c["primaryKey"] and c["name"] not in seen:
            seen.add(c["name"])
            emit(
                "nullable-in-unique-key",
                f"{t['key']}.{c['name']}",
                _column_target(t, c),
                "nullableUnique",
                {"table": t["name"], "column": c["name"]},
            )

    _index_rules(t, emit)


def _index_rules(t: dict[str, Any], emit: Emit) -> None:
    pk = [c["name"].lower() for c in t["columns"] if c["primaryKey"]]

    def lower(cols: list[str]) -> list[str]:
        return [c.lower() for c in cols]

    removed: set[str] = set()

    def remove_fix(ix: dict[str, Any]) -> dict[str, Any]:
        return _put(
            {"action": "remove_index"},
            tableId=t.get("id"),
            tableName=t["name"],
            indexId=ix.get("id"),
            indexName=ix["name"],
        )

    def target(ix: dict[str, Any]) -> dict[str, Any]:
        return _put(
            {"type": "index"}, tableId=t.get("id"), tableName=t["name"], indexId=ix.get("id"), indexName=ix["name"]
        )

    def shape(ix: dict[str, Any]) -> str:
        # two indexes are the same thing only when columns, predicate and method all agree: a partial index (or a hash
        # index) next to a full btree one is not a copy of it
        method = trim(ix.get("method") or "").lower()
        return f"{trim(ix.get('where') or '')}\u0000{'' if method == 'btree' else method}"

    # the shape of a full index with the default method, which is what a primary key is
    full = "\u0000"
    ordered = sorted(t["indexes"], key=lambda ix: locale_key(ix["name"]))
    # looked up by (columns, unique, shape) and by (columns, shape), so the checks cost one pass, not one scan per index
    kept_by_key: dict[tuple[str, bool, str], list[dict[str, Any]]] = {}
    first_unique: dict[tuple[str, str], dict[str, Any]] = {}
    for o in ordered:
        if o["unique"]:
            first_unique.setdefault((",".join(lower(o["columns"])), shape(o)), o)
    # exact duplicates (and copies of the primary key)
    for ix in ordered:
        cols = ",".join(lower(ix["columns"]))
        if len(ix["columns"]) == 0:
            continue
        copies_pk = (cols == ",".join(pk) and len(pk) > 0 and shape(ix) == full) if not ix["unique"] else False
        earlier = next(
            (o for o in kept_by_key.get((cols, ix["unique"], shape(ix)), ()) if o["name"] not in removed),
            None,
        )
        # a plain index next to a unique one on the same columns adds nothing, whichever of the two comes first
        unique_twin = first_unique.get((cols, shape(ix))) if not ix["unique"] else None
        dup = earlier if earlier is not None else unique_twin
        if not (copies_pk or dup):
            kept_by_key.setdefault((cols, ix["unique"], shape(ix)), []).append(ix)
        if copies_pk or dup:
            removed.add(ix["name"])
            if copies_pk:
                emit(
                    "duplicate-index",
                    f"{t['key']}.{ix['name']}",
                    target(ix),
                    "indexRepeatsPk",
                    {"index": ix["name"], "table": t["name"]},
                    remove_fix(ix),
                )
            else:
                assert dup is not None
                emit(
                    "duplicate-index",
                    f"{t['key']}.{ix['name']}",
                    target(ix),
                    "indexDuplicate",
                    {"index": ix["name"], "table": t["name"], "other": dup["name"]},
                    remove_fix(ix),
                )

    # overlapping: a non-unique index that is only the start of a longer one. `removed` no longer changes here, so the
    # first surviving index of each prefix is found once.
    prefix_owner: dict[tuple[int, str, str], dict[str, Any]] = {}
    for o in t["indexes"]:
        if o["name"] in removed:
            continue
        lowered = lower(o["columns"])
        for k in range(1, len(lowered)):
            prefix_owner.setdefault((k, ",".join(lowered[:k]), shape(o)), o)
    for ix in ordered:
        if ix["unique"] or ix["name"] in removed or len(ix["columns"]) == 0:
            continue
        a = lower(ix["columns"])
        longer = prefix_owner.get((len(a), ",".join(a), shape(ix)))
        covered_by_pk = shape(ix) == full and len(pk) > len(a) and ",".join(pk[: len(a)]) == ",".join(a)
        if longer or covered_by_pk:
            if longer:
                emit(
                    "overlapping-index",
                    f"{t['key']}.{ix['name']}",
                    target(ix),
                    "indexCovered",
                    {"index": ix["name"], "table": t["name"], "other": longer["name"]},
                    remove_fix(ix),
                )
            else:
                emit(
                    "overlapping-index",
                    f"{t['key']}.{ix['name']}",
                    target(ix),
                    "indexCoveredByPk",
                    {"index": ix["name"], "table": t["name"]},
                    remove_fix(ix),
                )


def _relationship_rules(desc: dict[str, Any], by_key: dict[str, dict[str, Any]], emit: Emit) -> None:
    for r in desc["relationships"]:
        frm = by_key.get(r["fromTable"])
        to = by_key.get(r["toTable"])
        if frm is None or to is None:
            continue
        from_cols = [_find_column(frm, n) for n in r["fromColumns"]]
        to_cols = [_find_column(to, n) for n in r["toColumns"]]
        key = f"{r['fromTable']}.{r['name']}.{','.join(r['fromColumns'])}"
        first = from_cols[0] if from_cols else None
        r_target = _put(
            {"type": "relationship"},
            relationshipId=r.get("id"),
            name=r["name"],
            tableId=frm.get("id"),
            tableName=frm["name"],
            columnId=first.get("id") if first else None,
            columnName=r["fromColumns"][0] if r["fromColumns"] else None,
        )

        # type mismatch
        for i in range(len(r["fromColumns"])):
            a = from_cols[i]
            b = to_cols[i] if i < len(to_cols) else None
            if a and b and canonical_type(a["type"]) != canonical_type(b["type"]):
                emit(
                    "foreign-key-type-mismatch",
                    f"{key}.{a['name']}",
                    r_target,
                    "fkTypeMismatch",
                    {
                        "from": frm["name"],
                        "column": a["name"],
                        "type": a["type"],
                        "to": to["name"],
                        "toColumn": b["name"],
                        "toType": b["type"],
                    },
                    _put(
                        {"action": "set_column_type"},
                        tableId=frm.get("id"),
                        tableName=frm["name"],
                        columnId=a.get("id"),
                        columnName=a["name"],
                        typeName=b["type"],
                    ),
                )

        # missing index: some index (or the primary key) must start with the FK columns
        wanted = [c.lower() for c in r["fromColumns"]]
        pk_cols = [c["name"].lower() for c in frm["columns"] if c["primaryKey"]]

        def starts(cols: list[str], wanted: list[str] = wanted) -> bool:
            return all(i < len(cols) and cols[i] == w for i, w in enumerate(wanted))

        indexed = (
            starts(pk_cols)
            or any(starts([c.lower() for c in ix["columns"]]) for ix in frm["indexes"])
            # a single-column unique constraint is an index too
            or (len(wanted) == 1 and first is not None and first["unique"] is True)
        )
        if not indexed and all(from_cols):
            emit(
                "foreign-key-without-index",
                key,
                r_target,
                "fkNoIndex",
                {"from": frm["name"], "columns": ", ".join(r["fromColumns"]), "to": _bare(r["toTable"])},
                _put(
                    {"action": "add_index"},
                    tableId=frm.get("id"),
                    tableName=frm["name"],
                    indexName=f"idx_{frm['name']}_{'_'.join(r['fromColumns'])}",
                    columnIds=[c.get("id") or "" for c in from_cols if c],
                    columnNames=r["fromColumns"],
                ),
            )


def _naming_rules(desc: dict[str, Any], config: LintConfig, emit: Emit) -> None:
    # case: snake_case vs camelCase over table and column names
    names: list[dict[str, Any]] = []
    for t in desc["tables"]:
        names.append({"kind": "table", "table": t, "name": t["name"], "style": name_style(t["name"])})
        for c in t["columns"]:
            names.append({"kind": "column", "table": t, "column": c, "name": c["name"], "style": name_style(c["name"])})
    snake = sum(1 for n in names if n["style"] == "snake")
    camel = sum(1 for n in names if n["style"] == "camel")
    naming = config.get("naming") or {}
    wanted: str | None
    if naming.get("style") == "snake_case":
        wanted = "snake"
    elif naming.get("style") == "camelCase":
        wanted = "camel"
    elif snake > 0 and camel > 0:
        wanted = "snake" if snake >= camel else "camel"
    else:
        wanted = None
    if wanted:
        # names already in use (lower case): a rename fix is only offered when its new name is free, and a name handed out
        # by one fix is taken for the next. Tables share a schema, columns share a table.
        taken: dict[str, set[str]] = {}

        def taken_in(scope: str, own: list[str]) -> set[str]:
            if scope not in taken:
                taken[scope] = {lower(x) for x in own}
            return taken[scope]

        for n in names:
            if n["style"] == "neutral" or n["style"] == wanted:
                continue
            to = to_snake_case(n["name"]) if wanted == "snake" else to_camel_case(n["name"])
            label = "snake_case" if wanted == "snake" else "camelCase"
            t = n["table"]
            if n["kind"] == "table":
                in_use = taken_in(f"t:{t['schema']}", [o["name"] for o in desc["tables"] if o["schema"] == t["schema"]])
            else:
                in_use = taken_in(f"c:{t['key']}", [c["name"] for c in t["columns"]])
            free = lower(to) == lower(n["name"]) or lower(to) not in in_use
            if free:
                in_use.add(lower(to))
            if n["kind"] == "table":
                emit(
                    "naming-case",
                    t["key"],
                    _table_target(t),
                    "tableCase",
                    {"name": n["name"], "style": label},
                    _put({"action": "rename_table"}, tableId=t.get("id"), tableName=t["name"], to=to) if free else None,
                )
            else:
                c = n["column"]
                emit(
                    "naming-case",
                    f"{t['key']}.{n['name']}",
                    _column_target(t, c),
                    "columnCase",
                    {"table": t["name"], "name": n["name"], "style": label},
                    _put(
                        {"action": "rename_column"},
                        tableId=t.get("id"),
                        tableName=t["name"],
                        columnId=c.get("id"),
                        columnName=n["name"],
                        to=to,
                    )
                    if free
                    else None,
                )

    # singular vs plural table names
    mode = naming.get("tables") or "consistent"
    if mode == "any":
        return
    tables = [t for t in desc["tables"] if not t["isView"]]
    plural = [t for t in tables if is_plural_name(t["name"])]
    singular = [t for t in tables if not is_plural_name(t["name"])]
    offenders: list[dict[str, Any]] = []
    expected = ""
    if mode == "plural":
        offenders, expected = singular, "plural"
    elif mode == "singular":
        offenders, expected = plural, "singular"
    elif plural and singular:
        plural_wins = len(plural) >= len(singular)
        offenders = singular if plural_wins else plural
        expected = "plural" if plural_wins else "singular"
    for t in offenders:
        emit(
            "naming-plural",
            t["key"],
            _table_target(t),
            "tableSingular" if expected == "plural" else "tablePlural",
            {"table": t["name"]},
        )


# --- config + reporting ---------------------------------------------------------------------------------------


def _is_object(value: Any) -> bool:
    """`value && typeof value === 'object'` in JavaScript: an empty array or object counts."""
    return isinstance(value, dict | list)


def _get(obj: Any, key: str) -> Any:
    return obj.get(key) if isinstance(obj, dict) else None


def normalize_config(raw: Any) -> LintConfig:
    """Drops anything that is not a known rule or value, so stored config can never break lint()."""
    out: LintConfig = {}
    if not _is_object(raw):
        return out
    rules = _get(raw, "rules")
    if _is_object(rules):
        out["rules"] = {}
        for info in RULES:
            r = _get(rules, info["id"])
            if not _is_object(r):
                continue
            enabled, severity = _get(r, "enabled"), _get(r, "severity")
            out["rules"][info["id"]] = {
                **({"enabled": enabled} if isinstance(enabled, bool) else {}),
                **({"severity": severity} if severity in ("error", "warning", "info") else {}),
            }
    naming = _get(raw, "naming")
    if _is_object(naming):
        style, tables = _get(naming, "style"), _get(naming, "tables")
        out["naming"] = {
            **({"style": style} if isinstance(style, str) and style in ("auto", "snake_case", "camelCase") else {}),
            **(
                {"tables": tables}
                if isinstance(tables, str) and tables in ("consistent", "plural", "singular", "any")
                else {}
            ),
        }
    return out


def summarize_findings(findings: list[Finding]) -> dict[str, int]:
    s = {"error": 0, "warning": 0, "info": 0, "total": len(findings)}
    for f in findings:
        s[f["severity"]] += 1
    return s


def exceeds(findings: list[Finding], threshold: str) -> bool:
    """True when anything is at or above the given severity; drives the CLI exit code."""
    return any(_SEVERITY_ORDER[f["severity"]] <= _SEVERITY_ORDER[threshold] for f in findings)


def format_finding(f: Finding) -> str:
    return f"{f['severity'].upper():<7} {f['ruleId']}  {f['message']}"
