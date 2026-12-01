"""Port of node-reference:server/src/diagrams/service.ts: what a diagram looks like to the person asking, and publishing (snapshots)."""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from typing import Any

from qbase_server.db.client import Db
from qbase_server.diagrams.permissions import can_write
from qbase_server.diagrams.summary import snapshot_stats_sql
from qbase_server.events import emit_publish
from qbase_server.lib.hash import diagram_hash_async

# the note of a snapshot made by auto-publish, which is the one kind that may be rewritten
AUTO_PUBLISH_NOTE = "Auto-published on save"

_SNAPSHOT_META = (
    'id::text as id, diagram_id::text as "diagramId", version, title, content_hash as "contentHash", '
    'published_by::text as "publishedBy", published_at as "publishedAt", note'
)


async def latest_snapshot(db: Db, diagram_id: str) -> dict[str, Any] | None:
    return await db.fetchrow(
        "select * from snapshots where diagram_id = CAST(:d AS uuid) order by version desc limit 1", {"d": diagram_id}
    )


async def latest_snapshot_meta(db: Db, diagram_id: str) -> dict[str, Any] | None:
    """The latest snapshot without its (large) content."""
    return await db.fetchrow(
        """select version, published_at as "publishedAt", content_hash as "contentHash" from snapshots
           where diagram_id = CAST(:d AS uuid) order by version desc limit 1""",
        {"d": diagram_id},
    )


async def latest_snapshot_listing(db: Db, diagram_ids: list[str]) -> dict[str, dict[str, Any]]:
    """What the list shows of each given diagram's latest snapshot: title, publish time and the stats computed in the
    database, never the content itself. The newest version of each diagram is found from the index alone; only those rows
    are then read."""
    if not diagram_ids:
        return {}
    rows = await db.fetch(
        f"""
        select s.diagram_id::text as "diagramId", s.title, s.published_at as "publishedAt", {snapshot_stats_sql("s")}
        from snapshots s
        join (select diagram_id, max(version) as newest_version from snapshots
              where diagram_id = any(CAST(:ids AS uuid[])) group by diagram_id) n
          on s.diagram_id = n.diagram_id and s.version = n.newest_version
        """,
        {"ids": diagram_ids},
    )
    return {r["diagramId"]: r for r in rows}


async def _current_hash(db: Db, d: dict[str, Any]) -> str:
    """The hash of a diagram's title and content: the stored one, filled in first if the row has none yet. A row that
    comes without its content has it read only in that case."""
    if d.get("contentHash"):
        return str(d["contentHash"])
    if "content" in d:
        content = d["content"]
    else:
        row = await db.fetchrow("select content from diagrams where id = CAST(:i AS uuid)", {"i": d["id"]})
        content = row["content"] if row else None
    digest = await diagram_hash_async(d["title"], content)
    # best effort and only into an empty slot: a save that landed meanwhile keeps its own
    with contextlib.suppress(Exception):
        await db.execute(
            "update diagrams set content_hash = :h where id = CAST(:i AS uuid) and content_hash is null",
            {"h": digest, "i": d["id"]},
        )
    return digest


async def _unpublished(db: Db, d: dict[str, Any], last: dict[str, Any] | None) -> bool:
    return last is None or last["contentHash"] != await _current_hash(db, d)


async def present_saved(db: Db, d: dict[str, Any], role: str) -> dict[str, Any]:
    """What a save answers with: the diagram without its content, which the editor just sent."""
    last = await latest_snapshot_meta(db, d["id"])
    return {
        "id": d["id"],
        "ownerId": d["ownerId"],
        "projectId": d["projectId"],
        "role": role,
        "publishedVersion": last["version"] if last else None,
        "publishedAt": last["publishedAt"] if last else None,
        "title": d["title"],
        "updatedAt": d["updatedAt"],
        "autoPublish": d["autoPublish"],
        "unpublishedChanges": await _unpublished(db, d, last),
    }


async def present_publish_status(db: Db, d: dict[str, Any]) -> dict[str, Any]:
    """What the publish badge needs: the newest version, whether the working copy differs from it, and the auto-publish
    switch. Never the content, so the badge can be refreshed after every save without moving the whole diagram."""
    last = await latest_snapshot_meta(db, d["id"])
    return {
        "publishedVersion": last["version"] if last else None,
        "publishedAt": last["publishedAt"] if last else None,
        "autoPublish": d["autoPublish"],
        "unpublishedChanges": await _unpublished(db, d, last),
    }


async def present_diagram(db: Db, d: dict[str, Any], role: str) -> dict[str, Any]:
    """What a member is allowed to see. Writers get the working copy; viewers only ever get the latest published snapshot
    (or no content if nothing is published)."""
    common = {"id": d["id"], "ownerId": d["ownerId"], "projectId": d["projectId"], "role": role}
    if can_write(role):
        # a writer needs the snapshot's version and hash, not its content
        last = await latest_snapshot_meta(db, d["id"])
        return {
            **common,
            "publishedVersion": last["version"] if last else None,
            "publishedAt": last["publishedAt"] if last else None,
            "title": d["title"],
            "content": d["content"],
            "updatedAt": d["updatedAt"],
            "autoPublish": d["autoPublish"],
            "unpublishedChanges": await _unpublished(db, d, last),
        }
    snap = await latest_snapshot(db, d["id"])
    return {
        **common,
        "publishedVersion": snap["version"] if snap else None,
        "publishedAt": snap["published_at"] if snap else None,
        # nothing published: nothing of the working copy, not even its title
        "title": snap["title"] if snap else "",
        "content": snap["content"] if snap else None,
        "updatedAt": snap["published_at"] if snap else None,
    }


async def publish_snapshot(
    db: Db,
    diagram_id: str,
    user_id: str,
    *,
    note: str | None = None,
    only_if_changed: bool = False,
    keep: int = 0,
    coalesce_seconds: int = 0,
    auto: bool = False,
) -> dict[str, Any] | None:
    """Creates the next snapshot. Locks the diagram row so concurrent publishes get consecutive version numbers. With
    `only_if_changed`, returns None when the working copy already matches the latest snapshot. The content is copied inside
    the database and never travels through this process.

    `keep`: keep only this many newest snapshots (0 keeps all). `coalesce_seconds`: when the latest snapshot is this same
    person's auto-publish from less than this many seconds ago, it is rewritten instead of followed by another copy.
    `auto`: this snapshot is an auto-publish, which the next one may rewrite."""
    async with db.transaction() as tx:
        # the row stays locked; only what is needed is read from it
        d = await tx.fetchrow(
            "select title, content_hash from diagrams where id = CAST(:d AS uuid) for update", {"d": diagram_id}
        )
        if d is None:
            return None
        # not the last snapshot's content, up to 50 MB: it is not needed
        last = await tx.fetchrow(
            """select id::text as id, version, content_hash, note, auto, published_by::text as published_by, published_at
               from snapshots where diagram_id = CAST(:d AS uuid) order by version desc limit 1""",
            {"d": diagram_id},
        )
        # every save keeps the hash current; a rename alone leaves it empty
        digest = d["content_hash"]
        if digest is None:
            row = await tx.fetchrow("select content from diagrams where id = CAST(:d AS uuid)", {"d": diagram_id})
            digest = await diagram_hash_async(d["title"], row["content"] if row else None)
        if only_if_changed and last is not None and last["content_hash"] == digest:
            return None

        if (
            coalesce_seconds
            and last is not None
            and auto
            and last["auto"]
            and last["published_by"] == user_id
            and (datetime.now(UTC) - last["published_at"]).total_seconds() < coalesce_seconds
        ):
            await tx.execute(
                """
                update snapshots
                set title = d.title, content = d.content, content_hash = CAST(:h AS text), published_at = now(),
                    stat_database_type = d.stat_database_type, stat_database_edition = d.stat_database_edition,
                    stat_table_count = d.stat_table_count, stat_relationship_count = d.stat_relationship_count,
                    stat_created_at = d.stat_created_at, stat_content_bytes = d.stat_content_bytes
                from diagrams d
                where d.id = CAST(:d AS uuid) and snapshots.id = CAST(:s AS uuid)
                """,
                {"h": digest, "d": diagram_id, "s": last["id"]},
            )
            meta = await tx.fetchrow(
                f"select {_SNAPSHOT_META} from snapshots where id = CAST(:s AS uuid)", {"s": last["id"]}
            )
            assert meta is not None
            row_out: dict[str, Any] = {**meta, "coalesced": True}
        else:
            version = (last["version"] if last else 0) + 1
            inserted = await tx.fetchrow(
                """
                insert into snapshots
                    (diagram_id, version, title, content, content_hash, published_by, note, auto,
                     stat_database_type, stat_database_edition, stat_table_count,
                     stat_relationship_count, stat_created_at, stat_content_bytes)
                select d.id, CAST(:v AS integer), d.title, d.content, CAST(:h AS text),
                       CAST(:u AS uuid), CAST(:n AS text), CAST(:a AS boolean),
                       d.stat_database_type, d.stat_database_edition, d.stat_table_count,
                       d.stat_relationship_count, d.stat_created_at, d.stat_content_bytes
                from diagrams d where d.id = CAST(:d AS uuid)
                returning id::text as id
                """,
                {"v": version, "h": digest, "u": user_id, "n": note, "a": auto, "d": diagram_id},
            )
            assert inserted is not None
            meta = await tx.fetchrow(
                f"select {_SNAPSHOT_META} from snapshots where id = CAST(:s AS uuid)", {"s": inserted["id"]}
            )
            assert meta is not None
            # retention: versions are consecutive, so everything this far back goes
            if keep and keep > 0:
                await tx.execute(
                    "delete from snapshots where diagram_id = CAST(:d AS uuid) and version <= :cut",
                    {"d": diagram_id, "cut": version - keep},
                )
            row_out = {**meta, "coalesced": False}
    emit_publish(diagram_id, row_out["version"])
    return row_out
