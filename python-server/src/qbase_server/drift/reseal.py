"""Port of node-reference:server/src/drift/reseal.ts: webhook URLs saved before they were encrypted."""

from __future__ import annotations

from qbase_server.db.client import Db
from qbase_server.drift.webhook import seal_webhook_url
from qbase_server.introspect.crypto_box import crypto_box_for


async def reseal_plaintext_webhooks(db: Db, secrets_key: str) -> int:
    """Webhook URLs saved before they were encrypted are still plain text in the table, and a token in their path sits there
    for anyone who can read it. Seals each one. Safe to run again and from several replicas at once: a row is only changed
    while it still holds the value that was read."""
    box = crypto_box_for(secrets_key, "webhook")
    rows = await db.fetch(
        """select diagram_id::text as diagram_id, webhook_url from drift_settings
           where webhook_url is not null and webhook_url not like 'v1:%' and webhook_url not like 'v2:%'
             and webhook_url not like 'v3:%'"""
    )
    sealed = 0
    for row in rows:
        if not row["webhook_url"]:
            continue
        sealed += await db.execute(
            """update drift_settings set webhook_url = :new
               where diagram_id = CAST(:d AS uuid) and webhook_url = :old""",
            {
                "new": seal_webhook_url(box, row["diagram_id"], row["webhook_url"]),
                "d": row["diagram_id"],
                "old": row["webhook_url"],
            },
        )
    return sealed
