"""Port of web/shared/change-text.ts: one readable line per change, and the groups of the re-sync checklist."""

from __future__ import annotations

from typing import Any

from qbase_shared.js import string

Change = dict[str, Any]
PossibleRename = dict[str, Any]


def _show(value: Any) -> str:
    return "none" if value is None or value == "" else string(value)


def _field_text(f: dict[str, Any]) -> str:
    field = f["field"]
    to = f.get("to")
    if field == "type":
        return f"type {_show(f.get('from'))} → {_show(to)}"
    if field == "nullable":
        return "now nullable" if to else "now NOT NULL"
    if field == "primaryKey":
        return "now primary key" if to else "no longer primary key"
    if field == "unique":
        return "now unique" if to else "no longer unique"
    if field == "identity":
        return "now auto-increment" if to else "no longer auto-increment"
    if field in ("default", "length", "precision", "scale"):
        return f"{field} {_show(f.get('from'))} → {_show(to)}"
    return "description changed"


def _cols(columns: list[str]) -> str:
    return ", ".join(columns)


def _relationship(r: dict[str, Any]) -> str:
    return f"{r['fromTable']}({_cols(r['fromColumns'])}) → {r['toTable']}({_cols(r['toColumns'])})"


def describe_change(c: Change) -> str:
    """One readable line per change, for the re-sync checklist and drift reports."""
    kind = c["kind"]
    if kind == "table_added":
        return f"Add {'view' if c['table'].get('isView') else 'table'} {c['table']['key']}"
    if kind == "table_removed":
        return f"Remove {'view' if c['table'].get('isView') else 'table'} {c['table']['key']}"
    if kind == "table_comment_changed":
        return f"Change description of {c['tableKey']}"
    if kind == "column_added":
        return f"Add column {c['tableKey']}.{c['column']['name']} ({c['column']['type']})"
    if kind == "column_removed":
        return f"Remove column {c['tableKey']}.{c['column']['name']}"
    if kind == "column_changed":
        return f"Change column {c['tableKey']}.{c['before']['name']}: {', '.join(_field_text(f) for f in c['changes'])}"
    if kind in ("index_added", "index_removed"):
        verb = "Add" if kind == "index_added" else "Remove"
        index = c["index"]
        return f"{verb} {'unique ' if index['unique'] else ''}index {index['name']} on {c['tableKey']} ({_cols(index['columns'])})"
    if kind == "relationship_added":
        return f"Add relationship {c['relationship']['name']}: {_relationship(c['relationship'])}"
    if kind == "relationship_removed":
        return f"Remove relationship {c['relationship']['name']}: {_relationship(c['relationship'])}"
    return f"Change relationship {c['after']['name']}: now {_relationship(c['after'])}"


def describe_rename(r: PossibleRename) -> str:
    if r["entity"] == "table":
        return f"Rename table {r['from']} → {r['to']} (keeps position, colour and relationships)"
    return f"Rename column {r['tableKey']}.{r['from']} → {r['to']}"


GROUP_ORDER = ["Tables", "Columns", "Indexes", "Relationships"]


def group_of(kind: str) -> str:
    """Display group, in the order the checklist shows them."""
    if kind.startswith("table_"):
        return "Tables"
    if kind.startswith("column_"):
        return "Columns"
    if kind.startswith("index_"):
        return "Indexes"
    return "Relationships"


def group_changes(changes: list[Change]) -> list[dict[str, Any]]:
    groups = [{"group": g, "changes": [c for c in changes if group_of(c["kind"]) == g]} for g in GROUP_ORDER]
    return [g for g in groups if g["changes"]]
