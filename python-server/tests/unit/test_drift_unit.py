"""The service half of node-reference:server/test/drift.test.ts (1 of 66 cases; the other 65 are black-box in
tests/blackbox/test_drift.py). White-box: qbase_server.drift.service (module not built yet).

Contract chosen: `run_drift_check(db, config, diagram_id, factory=None)` is a coroutine returning the string
'not_configured' when the diagram has no drift settings or does not exist (the route answers 409 not_configured for the
first).
"""

from __future__ import annotations

import asyncio

from helpers import Session, impl

QAUTH_ENV = {"QAUTH_URL": "https://qauth.example.com", "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32}


def test_says_why_a_check_could_not_start_instead_of_calling_it_a_check_already_running(
    session: Session, database_url
):
    owner = session.register_user("owner@example.com")
    bare = session.create_diagram(owner, "Bare")
    # no drift settings: the route says so, and so does the service
    res = session.client.post(f"/diagrams/{bare}/drift/check", headers=owner.headers)
    assert res.json()["error"] == "not_configured"
    service = impl("qbase_server.drift.service")
    db_client = impl("qbase_server.db.client")
    config = impl("qbase_server.config").load_config({"DATABASE_URL": database_url, **QAUTH_ENV})

    async def go():
        db = db_client.create_db(database_url)
        try:
            assert await service.run_drift_check(db, config, bare) == "not_configured"
            # nothing with this id at all
            assert await service.run_drift_check(db, config, "00000000-0000-4000-8000-000000000000") == "not_configured"
        finally:
            await db.close()

    asyncio.run(go())
