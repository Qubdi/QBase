"""White-box half of node-reference:server/test/reseal.test.ts (2 of 4 cases; the other 2 are black-box in
tests/blackbox/test_reseal.py). Modules not built yet.

Contract chosen: qbase_server.introspect.crypto_box.CryptoBox(secret, purpose=None) with decrypt(payload, context=None)
and decrypt_legacy_shared(payload); decrypt opens v1 values only with the box's own purpose key (no fallback to the
shared key) and raises on failure. qbase_server.reseal.reseal_stored_secrets(db, secrets_key=None, connection_key=None)
is a coroutine returning the list of per-column counts (empty when neither key is set).
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blackbox"))

import crypto_box_node as node_box  # noqa: E402  (writes the v1 test value; see that file)
from helpers import impl  # noqa: E402

SECRETS_KEY = "a-secrets-key-of-32-characters-yes"


class TestResealingStoredSecrets:
    def test_does_not_let_a_purpose_box_open_a_value_sealed_with_the_shared_key(self):
        crypto = impl("qbase_server.introspect.crypto_box")
        old = node_box.legacy(SECRETS_KEY, None, "x")
        webhook = crypto.CryptoBox(SECRETS_KEY, "webhook")
        raised = False
        try:
            webhook.decrypt(old)
        except Exception:
            raised = True
        assert raised
        assert crypto.CryptoBox(SECRETS_KEY).decrypt_legacy_shared(old) == "x"

    def test_skips_the_columns_whose_key_is_not_set(self, database_url):
        reseal = impl("qbase_server.reseal")
        db_client = impl("qbase_server.db.client")
        url = database_url

        async def go():
            db = db_client.create_db(url)
            try:
                return await reseal.reseal_stored_secrets(db, secrets_key=None, connection_key=None)
            finally:
                await db.close()

        assert asyncio.run(go()) == []
