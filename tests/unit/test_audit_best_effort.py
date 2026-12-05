"""White-box half of node-reference:server/test/audit-best-effort.test.ts (2 of 3 cases; the other is black-box in
tests/blackbox/test_audit_lost_row.py). Module not built yet.

Contract chosen: qbase.audit.audit(db_or_tx, user_id=..., action=...) is a coroutine. On a plain db a failed
insert is swallowed and logged with `logging.error`; inside a transaction the error propagates.
`db.transaction()` is an async context manager that yields the tx. `create_db(url)` has `await close()`.
"""

from __future__ import annotations

import asyncio
import logging

import psycopg
import pytest

from helpers import Session, impl


def mod(name: str):
    return impl(f"qbase.{name}")


def broken(conn):
    class Ctx:
        def __enter__(self):
            conn.execute("ALTER TABLE audit_log RENAME TO audit_log_away")

        def __exit__(self, *_exc):
            conn.execute("ALTER TABLE audit_log_away RENAME TO audit_log")

    return Ctx()


def test_still_fails_an_action_whose_audit_row_is_part_of_its_transaction(session: Session, database_url):
    admin = session.register_user("admin@example.com")
    # imported here, outside pytest.raises: a missing module must not pass as "the insert failed"
    db_client, audit_mod = mod("db.client"), mod("audit.audit")

    async def go():
        db = db_client.create_db(database_url)
        try:
            async with db.transaction() as tx:
                await audit_mod.audit(tx, user_id=admin.id, action="user.sign_in")
        finally:
            await db.close()

    with psycopg.connect(database_url, autocommit=True) as conn, broken(conn):
        with pytest.raises(mod("db.client").QueryError, match="insert into audit_log"):
            asyncio.run(go())


def test_is_swallowed_and_logged_on_the_plain_db(session: Session, database_url, caplog):
    admin = session.register_user("admin@example.com")

    async def go():
        db = mod("db.client").create_db(database_url)
        try:
            await mod("audit.audit").audit(db, user_id=admin.id, action="user.sign_in")
        finally:
            await db.close()

    with psycopg.connect(database_url, autocommit=True) as conn, broken(conn), caplog.at_level(logging.ERROR):
        asyncio.run(go())
    assert any(
        r.levelno == logging.ERROR and r.getMessage().startswith("Audit row lost (user.sign_in)") for r in caplog.records
    ), [r.getMessage() for r in caplog.records]
