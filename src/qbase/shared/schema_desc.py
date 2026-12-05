"""Port of web/shared/schema-desc.ts: the canonical description of a schema, from a QBase diagram or from an introspection,
so the two can be compared (re-sync, drift) and linted by one set of code."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from qbase.shared.js import WHITESPACE_RUN, trim

Desc = dict[str, Any]


def index_extras(where: str | None, method: str | None) -> dict[str, str]:
    """`where` and `method` of an index as the description keeps them: trimmed, empty and btree left out."""
    w = trim(where or "")
    m = trim(method or "").lower()
    out: dict[str, str] = {}
    if w:
        out["where"] = w
    if m and m != "btree":
        out["method"] = m
    return out


def table_key(schema: str | None, name: str) -> str:
    return f"{'' if schema is None else schema}.{name}"


_ALIASES = {
    "int": "integer",
    "int4": "integer",
    "int8": "bigint",
    "int2": "smallint",
    "serial": "integer",
    "serial4": "integer",
    "bigserial": "bigint",
    "serial8": "bigint",
    "smallserial": "smallint",
    "float8": "double precision",
    "float4": "real",
    "float": "double precision",
    "bool": "boolean",
    "bpchar": "char",
    "character": "char",
    "character varying": "varchar",
    "decimal": "numeric",
    "timestamp without time zone": "timestamp",
    "timestamp with time zone": "timestamptz",
    "time without time zone": "time",
    "time with time zone": "timetz",
}


def canonical_type(raw: str) -> str:
    lower = WHITESPACE_RUN.sub(" ", trim(raw).lower()).replace("_", " ")
    # the trailing run of "[]" pairs, found by walking back (a regex retries from every start on a long run)
    cut = len(lower)
    while cut >= 2 and lower[cut - 2 : cut] == "[]":
        cut -= 2
    arrays = lower[cut:]
    base = trim(lower[:cut])
    return f"{_ALIASES.get(base, base)}{arrays}"


def _length_or_null(value: Any) -> str | None:
    return str(value) if value and value != "null" else None


def metadata_to_desc(meta: Desc) -> Desc:
    views = meta.get("views") or []
    view_keys = {table_key(v["schema"], v["view_name"]) for v in views}
    table_infos = [
        {
            "schema": t["schema"],
            "name": t["table"],
            "isView": table_key(t["schema"], t["table"]) in view_keys,
            "comment": t.get("comment"),
        }
        for t in meta["tables"]
    ]
    known = {table_key(t["schema"], t["name"]) for t in table_infos}
    for v in views:
        if table_key(v["schema"], v["view_name"]) not in known:
            table_infos.append({"schema": v["schema"], "name": v["view_name"], "isView": True, "comment": None})

    def group(rows: list[Desc]) -> dict[tuple[str, str], list[Desc]]:
        groups: dict[tuple[str, str], list[Desc]] = defaultdict(list)
        for row in rows:
            groups[(row["schema"], row["table"])].append(row)
        return groups

    pk_rows, index_rows, column_rows = group(meta["pk_info"]), group(meta["indexes"]), group(meta["columns"])

    tables: list[Desc] = []
    for info in table_infos:
        mine = (info["schema"], info["name"])
        pk = {p["column"] for p in pk_rows.get(mine, [])}
        by_name: dict[str, list[Desc]] = {}
        for row in index_rows.get(mine, []):
            by_name.setdefault(row["name"], []).append(row)
        real_columns = {c["name"] for c in column_rows.get(mine, [])}
        indexes: list[Desc] = []
        for name, rows in by_name.items():
            # expression indexes cannot be drawn in QBase, so they are left out on this side too
            if not all(r["column"] in real_columns for r in rows):
                continue
            ordered = sorted(rows, key=lambda r: r["column_position"])
            indexes.append(
                {
                    "name": name,
                    "unique": bool(ordered[0]["unique"]),
                    "columns": [r["column"] for r in ordered],
                    **index_extras(ordered[0].get("where"), ordered[0].get("index_type")),
                }
            )
        unique_singles = {i["columns"][0] for i in indexes if i["unique"] and len(i["columns"]) == 1}
        columns: list[Desc] = []
        for c in sorted(column_rows.get(mine, []), key=lambda c: c["ordinal_position"]):
            precision = c.get("precision") or {}
            columns.append(
                {
                    "name": c["name"],
                    "type": canonical_type(c["type"]) + ("[]" if c.get("is_array") else ""),
                    "nullable": bool(c["nullable"]),
                    "primaryKey": c["name"] in pk,
                    "unique": c["name"] in unique_singles,
                    "default": c.get("default") or None,
                    "length": _length_or_null(c.get("character_maximum_length")),
                    "precision": precision.get("precision"),
                    "scale": precision.get("scale"),
                    "identity": bool(c.get("is_identity")),
                    "comment": c.get("comment") or None,
                }
            )
        tables.append(
            {
                "key": table_key(info["schema"], info["name"]),
                "schema": info["schema"],
                "name": info["name"],
                "isView": info["isView"],
                "comment": info["comment"] or None,
                "columns": columns,
                "indexes": [] if info["isView"] else indexes,
            }
        )

    relationships = [
        {
            "name": fk["foreign_key_name"],
            "fromTable": table_key(fk["schema"], fk["table"]),
            "fromColumns": [fk["column"]],
            "toTable": table_key(
                fk.get("reference_schema") if fk.get("reference_schema") is not None else fk["schema"],
                fk["reference_table"],
            ),
            "toColumns": [fk["reference_column"]],
        }
        for fk in meta["fk_info"]
    ]
    return {"tables": tables, "relationships": relationships}


def diagram_to_desc(diagram: Desc) -> Desc:
    d_tables = diagram.get("tables") or []
    table_by_id = {t["id"]: t for t in d_tables}

    def key_of(t: Desc) -> str:
        return table_key(t.get("schema"), t["name"])

    tables: list[Desc] = []
    for t in d_tables:
        field_name = {f["id"]: f["name"] for f in t["fields"]}
        columns = []
        for f in t["fields"]:
            length = f.get("characterMaximumLength")
            columns.append(
                {
                    "name": f["name"],
                    "type": canonical_type(f["type"]["name"]) + ("[]" if f.get("isArray") else ""),
                    "nullable": f.get("nullable", True),
                    "primaryKey": bool(f.get("primaryKey", False)),
                    "unique": bool(f.get("unique", False)),
                    "default": f["default"] if f.get("default") else None,
                    "length": str(length) if length and length != "null" else None,
                    "precision": f.get("precision"),
                    "scale": f.get("scale"),
                    "identity": bool(f.get("increment")),
                    "comment": f["comments"] if f.get("comments") else None,
                    "id": f["id"],
                }
            )
        # an index on an expression has no field to point at; the database side leaves such indexes out too
        indexes = [
            {
                "name": i["name"],
                "unique": bool(i.get("unique", False)),
                "columns": [field_name[x] for x in i["fieldIds"]],
                **index_extras(i.get("where"), i.get("type")),
                "id": i["id"],
            }
            for i in (t.get("indexes") or [])
            if len(i["fieldIds"]) > 0 and all(x in field_name for x in i["fieldIds"])
        ]
        tables.append(
            {
                "key": key_of(t),
                "schema": t.get("schema") or "",
                "name": t["name"],
                "isView": bool(t.get("isView")),
                "comment": t["comments"] if t.get("comments") else None,
                "columns": columns,
                "indexes": [] if t.get("isView") else indexes,
                "id": t["id"],
            }
        )

    relationships: list[Desc] = []
    for r in diagram.get("relationships") or []:
        # QBase's source is the referenced table, the target holds the foreign key
        to = table_by_id.get(r["sourceTableId"])
        frm = table_by_id.get(r["targetTableId"])
        if to is None or frm is None:
            continue
        to_col = next((f["name"] for f in to["fields"] if f["id"] == r["sourceFieldId"]), None)
        from_col = next((f["name"] for f in frm["fields"] if f["id"] == r["targetFieldId"]), None)
        if not to_col or not from_col:
            continue
        relationships.append(
            {
                "name": r["name"],
                "fromTable": key_of(frm),
                "fromColumns": [from_col],
                "toTable": key_of(to),
                "toColumns": [to_col],
                "id": r["id"],
            }
        )
    return {"tables": tables, "relationships": relationships}
