"""The lock-release case of node-reference:server/test/db-scale.test.ts (1 of 13 cases). White-box: qbase_server.db.client.

Contract chosen: `with_advisory_lock(db, key, fn, wait=bool)` is a coroutine: it runs `fn` (a coroutine function) while
this process holds the Postgres advisory lock `key` on a connection of its own and returns {"ran": True, "value": v};
with wait=False and the lock taken elsewhere it returns {"ran": False} without running `fn`. The lock is given back
after the work, even when `fn` raises (the error propagates). MAINTENANCE_LOCK = 7_155_002.
"""

from __future__ import annotations

import asyncio

import pytest

from helpers import Session, impl

MAINTENANCE_LOCK = 7_155_002


def test_hands_the_lock_back_after_the_work_even_when_it_throws(session: Session, database_url):
    client = impl("qbase_server.db.client")

    async def boom():
        raise RuntimeError("boom")

    async def ok():
        return "ok"

    async def go():
        db = client.create_db(database_url)
        try:
            with pytest.raises(RuntimeError, match="boom"):
                await client.with_advisory_lock(db, MAINTENANCE_LOCK, boom, wait=True)
            again = await client.with_advisory_lock(db, MAINTENANCE_LOCK, ok, wait=False)
            assert again == {"ran": True, "value": "ok"}
        finally:
            await db.close()

    asyncio.run(go())
