"""Port of node-reference:server/src/diagrams/summary.ts: what a diagram list shows about each diagram, read from its content, and the SQL
that reads the same numbers for rows that have none stored."""

from __future__ import annotations

from typing import Any


def _text(v: Any) -> str | None:
    return v if isinstance(v, str) and v != "" else None


def _count(v: Any) -> int:
    return len(v) if isinstance(v, list) else 0


def diagram_stats(content: Any) -> dict[str, Any]:
    """The same numbers the SQL below computes, for content already in memory."""
    c = content if isinstance(content, dict) else {}
    return {
        "databaseType": _text(c.get("databaseType")),
        "databaseEdition": _text(c.get("databaseEdition")),
        "tableCount": _count(c.get("tables")),
        "relationshipCount": _count(c.get("relationships")),
        "createdAt": _text(c.get("createdAt")),
    }


def stat_values(content: Any, content_bytes: int) -> dict[str, Any]:
    """The stat columns of a row about to be written, from the content it will hold."""
    s = diagram_stats(content)
    return {
        "stat_database_type": s["databaseType"],
        "stat_database_edition": s["databaseEdition"],
        "stat_table_count": s["tableCount"],
        "stat_relationship_count": s["relationshipCount"],
        "stat_created_at": s["createdAt"],
        "stat_content_bytes": content_bytes,
    }


def content_stat_sql(col: str) -> dict[str, str]:
    """The SQL that works the numbers out of a jsonb diagram, for rows that have none stored."""
    return {
        "databaseType": f"nullif({col}->>'databaseType', '')",
        "databaseEdition": f"nullif({col}->>'databaseEdition', '')",
        "tableCount": f"case when jsonb_typeof({col}->'tables') = 'array' then jsonb_array_length({col}->'tables') else 0 end",
        "relationshipCount": f"case when jsonb_typeof({col}->'relationships') = 'array' then jsonb_array_length({col}->'relationships') else 0 end",
        "createdAt": f"nullif({col}->>'createdAt', '')",
        "bytes": f"octet_length({col}::text)",
    }


def snapshot_stats_sql(alias: str = "s") -> str:
    """The stat columns of a snapshot row, as select items: the stored numbers, or taken from the content for the rows
    the start-up fill has not reached (their table count is null)."""
    fallback = content_stat_sql(f"{alias}.content")

    def stored(column: str, computed: str) -> str:
        return f"case when {alias}.stat_table_count is null then {computed} else {alias}.{column} end"

    return ", ".join(
        [
            f'{stored("stat_database_type", fallback["databaseType"])} as "databaseType"',
            f'{stored("stat_database_edition", fallback["databaseEdition"])} as "databaseEdition"',
            f'coalesce({alias}.stat_table_count, {fallback["tableCount"]}) as "tableCount"',
            f'coalesce({alias}.stat_relationship_count, {fallback["relationshipCount"]}) as "relationshipCount"',
            f'{stored("stat_created_at", fallback["createdAt"])} as "createdAt"',
        ]
    )


# a diagram's content size in bytes: the stored one, or measured for a row without one
DIAGRAM_BYTES_SQL = "coalesce(d.stat_content_bytes, octet_length(d.content::text))"
SNAPSHOT_BYTES_SQL = "coalesce(s.stat_content_bytes, octet_length(s.content::text))"
