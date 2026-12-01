"""Port of node-reference:server/src/introspect/filter.ts: keeps only the chosen tables of an introspection."""

from __future__ import annotations

from typing import Any


def filter_metadata(metadata: dict[str, Any], selected: list[str] | None) -> dict[str, Any]:
    """Keeps only the chosen tables ("schema.table"). Foreign keys survive only when both ends are kept, so the diagram never
    points at a missing table. An undefined or empty selection keeps everything."""
    if not selected:
        return metadata
    keep = set(selected)

    def has(schema: str, table: str) -> bool:
        return f"{schema}.{table}" in keep

    out = {
        **metadata,
        "tables": [t for t in metadata["tables"] if has(t["schema"], t["table"])],
        "views": [v for v in metadata.get("views", []) if has(v["schema"], v["view_name"])],
        "columns": [c for c in metadata["columns"] if has(c["schema"], c["table"])],
        "pk_info": [p for p in metadata["pk_info"] if has(p["schema"], p["table"])],
        "indexes": [i for i in metadata["indexes"] if has(i["schema"], i["table"])],
        "fk_info": [
            f
            for f in metadata["fk_info"]
            if has(f["schema"], f["table"])
            and has(
                f.get("reference_schema") if f.get("reference_schema") is not None else f["schema"],
                f["reference_table"],
            )
        ],
    }
    if metadata.get("check_constraints") is not None:
        out["check_constraints"] = [c for c in metadata["check_constraints"] if has(c["schema"], c["table"])]
    return out


def safe_message(err: object, secrets: list[str]) -> str:
    """Error text for the client with the password scrubbed out, whatever the driver said."""
    message = str(err) if isinstance(err, Exception) else "connection failed"
    for secret in secrets:
        if secret:
            message = message.replace(secret, "***")
    return message[:300]
