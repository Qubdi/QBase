"""Port of node-reference:server/src/diagrams/poke.ts: asking whoever holds a diagram's edit lock to step out, and the answers."""

from __future__ import annotations

from typing import Any

from qbase_server.db.client import Db
from qbase_server.diagrams.lock import HANDOFF_PREFIX, HANDOFF_SECONDS, reserve_lock
from qbase_server.events import LockEvent, emit_lock_event
from qbase_server.lib.pg_errors import is_foreign_key_violation, is_unique_violation
from qbase_server.lib.respond import iso

# how long a poke waits for the holder's answer
POKE_WAIT_SECONDS = 60
# how long after poking someone may poke the same diagram again, whatever the answer was
POKE_COOLDOWN_SECONDS = 5 * 60
# how long an answer is kept for a requester whose stream was down when it came
POKE_RESULT_SECONDS = 2 * 60


async def _live_holder(db: Db, diagram_id: str) -> dict[str, Any] | None:
    """Who holds the lock of a diagram right now, if anyone does."""
    return await db.fetchrow(
        """select l.user_id::text as "userId", l.editor_id as "editorId", u.email
           from diagram_locks l join users u on u.id = l.user_id
           where l.diagram_id = CAST(:d AS uuid) and l.expires_at > now()""",
        {"d": diagram_id},
    )


async def send_poke(db: Db, diagram_id: str, requester: dict[str, str], editor_id: str) -> dict[str, Any] | None:
    """Asks whoever holds a diagram's lock to step out. Without a live holder there is nobody to ask, so the requester
    simply gets the lock. Returns None when the diagram is gone.

    Results: {"status": "granted"} | {"status": "sent", "pokeId", "expiresAt", "holder"} |
    {"status": "cooldown", "retryAfterSeconds"} | {"status": "pending"} | {"status": "unavailable"}."""
    try:
        for _ in range(2):
            holder = await _live_holder(db, diagram_id)
            if holder and holder["editorId"].startswith(HANDOFF_PREFIX):
                # handed to someone whose page is about to claim it: already the requester's own, or there is no open
                # tab to ask
                return {"status": "granted"} if holder["userId"] == requester["id"] else {"status": "unavailable"}
            if holder is None or (holder["userId"] == requester["id"] and holder["editorId"] == editor_id):
                # free (or already this editor's): the requester's page reloads to show the latest copy, so the lock is
                # kept for it, not for the id this page has now
                if await reserve_lock(db, diagram_id, requester["id"], editor_id):
                    return {"status": "granted"}
                continue  # someone took it between the two reads: look again

            last = await db.fetchrow(
                f"""select ceil(extract(epoch from (created_at + make_interval(secs => {POKE_COOLDOWN_SECONDS}) - now())))::int as wait
                    from lock_pokes where diagram_id = CAST(:d AS uuid) and requester_id = CAST(:r AS uuid)
                    order by created_at desc limit 1""",
                {"d": diagram_id, "r": requester["id"]},
            )
            if last and last["wait"] > 0:
                return {"status": "cooldown", "retryAfterSeconds": last["wait"]}

            # a poke nobody answered in time no longer holds the place
            await db.execute(
                """update lock_pokes set status = 'expired'
                   where diagram_id = CAST(:d AS uuid) and status = 'pending' and expires_at <= now()""",
                {"d": diagram_id},
            )
            try:
                poke = await db.fetchrow(
                    f"""insert into lock_pokes (diagram_id, requester_id, requester_editor_id, holder_id, holder_editor_id, expires_at)
                        values (CAST(:d AS uuid), CAST(:r AS uuid), :re, CAST(:h AS uuid), :he, now() + make_interval(secs => {POKE_WAIT_SECONDS}))
                        returning id::text as id, expires_at as "expiresAt\"""",
                    {
                        "d": diagram_id,
                        "r": requester["id"],
                        "re": editor_id,
                        "h": holder["userId"],
                        "he": holder["editorId"],
                    },
                )
            except Exception as err:
                # the unique index lets one poke wait at a time
                if is_unique_violation(err):
                    return {"status": "pending"}
                raise
            assert poke is not None
            emit_lock_event(
                {
                    "kind": "poke",
                    "diagramId": diagram_id,
                    "toUser": holder["userId"],
                    "toEditor": holder["editorId"],
                    "pokeId": poke["id"],
                    "from": requester["email"],
                    "expiresAt": iso(poke["expiresAt"]),
                }
            )
            return {"status": "sent", "pokeId": poke["id"], "expiresAt": poke["expiresAt"], "holder": holder["email"]}
        return {"status": "unavailable"}
    except Exception as err:
        # the diagram was deleted while this ran
        if is_foreign_key_violation(err):
            return None
        raise


async def answer_poke(
    db: Db, diagram_id: str, poke_id: str, answerer: dict[str, str], editor_id: str, accept: bool
) -> dict[str, str]:
    """The holder's answer to a poke. Agreeing sets the lock aside for the requester (see `reserve_lock`) in the same
    statement that checks the holder still has it, so nobody can slip in between; the requester's tab is then told. Only
    the tab that was asked may answer.

    Results: ok | not_found (no such poke, or not made to this editor) | expired | answered | lock_changed."""
    async with db.transaction() as tx:
        poke = await tx.fetchrow(
            """select requester_id::text as requester_id, requester_editor_id, holder_id::text as holder_id,
                      holder_editor_id, status, (expires_at <= now()) as over
               from lock_pokes where id = CAST(:p AS uuid) and diagram_id = CAST(:d AS uuid) for update""",
            {"p": poke_id, "d": diagram_id},
        )
        if poke is None or poke["holder_id"] != answerer["id"] or poke["holder_editor_id"] != editor_id:
            return {"status": "not_found"}
        if poke["status"] != "pending":
            return {"status": "expired" if poke["status"] == "expired" else "answered"}

        async def close(status: str) -> None:
            await tx.execute(
                "update lock_pokes set status = :s, answered_at = now() where id = CAST(:p AS uuid)",
                {"s": status, "p": poke_id},
            )

        if poke["over"]:
            await close("expired")
            return {"status": "expired"}
        if accept:
            moved = await tx.fetch(
                f"""update diagram_locks set user_id = CAST(:r AS uuid), editor_id = :h,
                        expires_at = now() + make_interval(secs => {HANDOFF_SECONDS})
                    where diagram_id = CAST(:d AS uuid) and user_id = CAST(:holder AS uuid) and editor_id = :he
                      and expires_at > now() returning diagram_id""",
                {
                    "r": poke["requester_id"],
                    "h": f"{HANDOFF_PREFIX}{poke_id}",
                    "d": diagram_id,
                    "holder": poke["holder_id"],
                    "he": poke["holder_editor_id"],
                },
            )
            if not moved:
                await close("expired")
                return {"status": "lock_changed"}
        await close("accepted" if accept else "declined")
    emit_lock_event(
        {
            "kind": "poke-result",
            "diagramId": diagram_id,
            "toUser": poke["requester_id"],
            "toEditor": poke["requester_editor_id"],
            "pokeId": poke_id,
            "outcome": "accepted" if accept else "declined",
        }
    )
    return {"status": "ok"}


async def settle_pokes_on_release(db: Db, diagram_id: str, holder_id: str, holder_editor_id: str) -> None:
    """The holder let go of the diagram while someone was waiting for its answer: that is an answer too. The diagram is set
    aside for the one who waited, and its tab is told. Called after a lock is released."""
    left = await db.fetch(
        """update lock_pokes set status = 'left', answered_at = now()
           where diagram_id = CAST(:d AS uuid) and holder_id = CAST(:h AS uuid) and holder_editor_id = :he and status = 'pending'
           returning id::text as id, requester_id::text as requester_id, requester_editor_id""",
        {"d": diagram_id, "h": holder_id, "he": holder_editor_id},
    )
    for poke in left:
        # unless someone took the free diagram in the meantime
        done = await db.fetch(
            f"""insert into diagram_locks (diagram_id, user_id, editor_id, expires_at)
                values (CAST(:d AS uuid), CAST(:u AS uuid), :e, now() + make_interval(secs => {HANDOFF_SECONDS}))
                on conflict do nothing returning diagram_id""",
            {"d": diagram_id, "u": poke["requester_id"], "e": f"{HANDOFF_PREFIX}{poke['id']}"},
        )
        # "left" tells the one who waited that the diagram is theirs to take: say it only when it was set aside for them,
        # not when someone else won
        if not done:
            continue
        emit_lock_event(
            {
                "kind": "poke-result",
                "diagramId": diagram_id,
                "toUser": poke["requester_id"],
                "toEditor": poke["requester_editor_id"],
                "pokeId": poke["id"],
                "outcome": "left",
            }
        )


async def poke_snapshot(db: Db, diagram_id: str, user_id: str, editor_id: str) -> list[LockEvent]:
    """What an editor that has just opened its stream may have missed: the poke waiting for its answer, if it holds the
    lock, and the answer to its own poke, if that came while it was away. Events are not replayed, so a stream that dropped
    at the wrong moment would otherwise never hear them."""
    events: list[LockEvent] = []
    holder = await _live_holder(db, diagram_id)
    if holder and holder["userId"] == user_id and holder["editorId"] == editor_id:
        waiting = await db.fetchrow(
            """select p.id::text as id, p.expires_at as "expiresAt", u.email as "from"
               from lock_pokes p join users u on u.id = p.requester_id
               where p.diagram_id = CAST(:d AS uuid) and p.holder_id = CAST(:u AS uuid) and p.holder_editor_id = :e
                 and p.status = 'pending' and p.expires_at > now()
               order by p.created_at desc limit 1""",
            {"d": diagram_id, "u": user_id, "e": editor_id},
        )
        if waiting:
            events.append(
                {
                    "kind": "poke",
                    "diagramId": diagram_id,
                    "toUser": user_id,
                    "toEditor": editor_id,
                    "pokeId": waiting["id"],
                    "from": waiting["from"],
                    "expiresAt": iso(waiting["expiresAt"]),
                }
            )
    answered = await db.fetchrow(
        f"""select id::text as id, status from lock_pokes
            where diagram_id = CAST(:d AS uuid) and requester_id = CAST(:u AS uuid) and requester_editor_id = :e
              and status in ('accepted', 'declined', 'left')
              and answered_at > now() - make_interval(secs => {POKE_RESULT_SECONDS})
            order by answered_at desc limit 1""",
        {"d": diagram_id, "u": user_id, "e": editor_id},
    )
    if answered:
        events.append(
            {
                "kind": "poke-result",
                "diagramId": diagram_id,
                "toUser": user_id,
                "toEditor": editor_id,
                "pokeId": answered["id"],
                "outcome": answered["status"],
            }
        )
    return events
