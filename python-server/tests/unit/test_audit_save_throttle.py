"""Port of node-reference:server/test/audit-save-throttle.test.ts (2 cases). White-box: qbase_server.audit.audit (module not built yet).

Contract chosen: `audit_diagram_save(db, user_id=..., diagram_id=..., interval_minutes=...)` is a coroutine; at most one
'diagram.update' row per diagram per interval, however many calls arrive at the same moment; interval 0 writes every one.
"""

from __future__ import annotations

import asyncio

import psycopg

from helpers import Session, impl


def test_writes_one_row_for_saves_that_arrive_at_the_same_moment(session: Session, database_url):
    user = session.register_user("admin@example.com")
    diagram_id = session.create_diagram(user, "Saved often")
    audit = impl("qbase_server.audit.audit")
    db_client = impl("qbase_server.db.client")

    async def burst(db):
        await asyncio.gather(
            *[audit.audit_diagram_save(db, user_id=user.id, diagram_id=diagram_id, interval_minutes=5) for _ in range(10)]
        )

    async def go(conn):
        db = db_client.create_db(database_url)
        try:
            # repeated: one lucky interleaving must not hide a race
            for round_ in range(15):
                conn.execute("delete from audit_log")
                await burst(db)
                n = conn.execute(
                    "select count(*) from audit_log where diagram_id = %s and action = 'diagram.update'", (diagram_id,)
                ).fetchone()[0]
                assert n == 1, f"round {round_}"
        finally:
            await db.close()

    with psycopg.connect(database_url, autocommit=True) as conn:
        asyncio.run(go(conn))


def test_writes_a_row_for_every_save_when_the_interval_is_0(session: Session, database_url):
    user = session.register_user("admin@example.com")
    diagram_id = session.create_diagram(user, "Saved often")
    audit = impl("qbase_server.audit.audit")

    async def go():
        db = impl("qbase_server.db.client").create_db(database_url)
        try:
            for _ in range(3):
                await audit.audit_diagram_save(db, user_id=user.id, diagram_id=diagram_id, interval_minutes=0)
        finally:
            await db.close()

    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("delete from audit_log")
        asyncio.run(go())
        n = conn.execute(
            "select count(*) from audit_log where diagram_id = %s and action = 'diagram.update'", (diagram_id,)
        ).fetchone()[0]
    assert n == 3
