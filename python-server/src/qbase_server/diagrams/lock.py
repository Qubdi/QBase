"""Port of node-reference:server/src/diagrams/lock.ts: one editor at a time. A diagram's edit lock lasts while its editor renews it."""

from __future__ import annotations

import uuid
from typing import Any

from qbase_server.db.client import Db

# how long a lock lasts without being renewed by its editor
LOCK_TTL_SECONDS = 90

# A lock handed to someone (see `reserve_lock`) is held under an editor id that starts with this, until one of that
# person's pages claims it. The page that was asked for it is about to reload, and a reloaded page is a new editor with
# a new id, so the lock cannot be kept under the old one.
HANDOFF_PREFIX = "handoff:"
# how long a handed-over lock waits to be claimed before it runs out
HANDOFF_SECONDS = 60


async def acquire_lock(db: Db, diagram_id: str, user_id: str, editor_id: str) -> dict[str, Any]:
    """Takes the edit lock of a diagram, or renews it when `editor_id` already holds it. Someone else's lock is only taken
    over once it has run out. A lock handed over to this user and not yet claimed is theirs to take, under any editor id.
    The check and the write are one statement, so two editors cannot both win.

    Returns {"held": True} or {"held": False, "holder": <email>}."""
    # a lock released between the two statements leaves nobody to name: retry
    for _ in range(2):
        won = await db.fetch(
            """
            insert into diagram_locks (diagram_id, user_id, editor_id, expires_at)
            values (CAST(:d AS uuid), CAST(:u AS uuid), :e, now() + make_interval(secs => CAST(:ttl AS integer)))
            on conflict (diagram_id) do update set user_id = CAST(:u AS uuid), editor_id = :e,
                expires_at = now() + make_interval(secs => CAST(:ttl AS integer))
            where diagram_locks.expires_at <= now()
               or (diagram_locks.user_id = CAST(:u AS uuid)
                   and (diagram_locks.editor_id = :e or diagram_locks.editor_id like :prefix))
            returning diagram_id
            """,
            {"d": diagram_id, "u": user_id, "e": editor_id, "ttl": LOCK_TTL_SECONDS, "prefix": HANDOFF_PREFIX + "%"},
        )
        if won:
            return {"held": True}
        holder = await db.fetchrow(
            """select u.email from diagram_locks l join users u on u.id = l.user_id where l.diagram_id = CAST(:d AS uuid)""",
            {"d": diagram_id},
        )
        if holder:
            return {"held": False, "holder": holder["email"]}
    return {"held": False, "holder": "Someone else"}


async def reserve_lock(db: Db, diagram_id: str, user_id: str, editor_id: str) -> bool:
    """Sets the lock aside for a user whose page is about to reload: it takes a free or run-out lock, or turns the one
    `editor_id` holds into a handed-over one. Nobody else can take it until it runs out, and any page of this user can
    claim it (see `acquire_lock`). Says whether it was done."""
    handoff = f"{HANDOFF_PREFIX}{uuid.uuid4()}"
    won = await db.fetch(
        """
        insert into diagram_locks (diagram_id, user_id, editor_id, expires_at)
        values (CAST(:d AS uuid), CAST(:u AS uuid), :h, now() + make_interval(secs => CAST(:secs AS integer)))
        on conflict (diagram_id) do update set user_id = CAST(:u AS uuid), editor_id = :h,
            expires_at = now() + make_interval(secs => CAST(:secs AS integer))
        where diagram_locks.expires_at <= now()
           or (diagram_locks.user_id = CAST(:u AS uuid) and diagram_locks.editor_id = :e)
        returning diagram_id
        """,
        {"d": diagram_id, "u": user_id, "h": handoff, "e": editor_id, "secs": HANDOFF_SECONDS},
    )
    return len(won) > 0


async def release_lock(db: Db, diagram_id: str, user_id: str, editor_id: str) -> bool:
    """Lets go of a lock, if this editor holds it; says whether it did."""
    count = await db.execute(
        "delete from diagram_locks where diagram_id = CAST(:d AS uuid) and user_id = CAST(:u AS uuid) and editor_id = :e",
        {"d": diagram_id, "u": user_id, "e": editor_id},
    )
    return count > 0
