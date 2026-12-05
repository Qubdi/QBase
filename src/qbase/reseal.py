"""Port of node-reference:server/src/reseal.ts: writes every encrypted value the server keeps in the current format, under the key of its own
purpose (each bound to its row's id):
- drift webhook URLs (`drift_settings.webhook_url`, purpose `webhook`)
- share-link tokens (`share_links.token_enc`, purpose `share-link`)
- saved connection passwords (`saved_connections.password_enc`, no purpose)
- QAuth refresh tokens (`sessions.idp_refresh_enc`, purpose `qauth-refresh`, bound to the session id)

Values from before purposes existed were sealed with the shared key; they are opened with it here, once, and
`CryptoBox.decrypt` no longer falls back to it. Run at start; safe to run again."""

from __future__ import annotations

from typing import Any

from qbase.db.client import Db
from qbase.introspect.crypto_box import CryptoBox, crypto_box_for

# rows read and rewritten together
BATCH = 200


def _open_legacy(box: CryptoBox, stored: str) -> str | None:
    """Opens a value in the v1 format: under the box's own key, else (for a value sealed before purposes existed) under the
    shared key. None when neither opens it, for example after the key was changed."""
    try:
        return box.decrypt(stored)
    except Exception:
        pass
    try:
        return box.decrypt_legacy_shared(stored)
    except Exception:
        return None


async def _reseal_column(
    db: Db, column: str, table: str, id_column: str, enc_column: str, box: CryptoBox, bound: bool, id_type: str = "uuid"
) -> dict[str, Any]:
    """Re-seals every v1 value of one column as v2 under the box's own key (as v3, bound to the row's id, for a `bound`
    column, whose v2 values are rewritten too). Each batch is one transaction, and a row is only changed while it still holds
    the value that was read, so running it again, or on several replicas at once, does no harm. A value that cannot be opened
    is left as it is and counted."""
    count: dict[str, Any] = {"column": column, "resealed": 0, "unreadable": 0}
    after: str | None = None
    like = f"({enc_column} like 'v1:%' or {enc_column} like 'v2:%')" if bound else f"{enc_column} like 'v1:%'"
    while True:
        rows = await db.fetch(
            f"""select {id_column}::text as id, {enc_column} as enc from {table}
                where {like} and (CAST(:after AS text) is null or {id_column}::text > CAST(:after AS text))
                order by {id_column}::text limit :n""",
            {"after": after, "n": BATCH},
        )
        if not rows:
            return count
        async with db.transaction() as tx:
            for row in rows:
                plain = _open_legacy(box, row["enc"])
                if plain is None:
                    count["unreadable"] += 1
                    continue
                count["resealed"] += await tx.execute(
                    f"update {table} set {enc_column} = :new where {id_column} = CAST(:i AS {id_type}) and {enc_column} = :old",
                    {
                        "new": box.encrypt(plain, row["id"]) if bound else box.encrypt(plain),
                        "i": row["id"],
                        "old": row["enc"],
                    },
                )
        after = rows[-1]["id"]


async def reseal_stored_secrets(
    db: Db, secrets_key: str | None = None, connection_key: str | None = None
) -> list[dict[str, Any]]:
    done: list[dict[str, Any]] = []
    if secrets_key:
        done.append(
            await _reseal_column(
                db,
                "sessions.idp_refresh_enc",
                "sessions",
                "id",
                "idp_refresh_enc",
                crypto_box_for(secrets_key, "qauth-refresh"),
                True,
                "text",
            )
        )
        done.append(
            await _reseal_column(
                db,
                "drift_settings.webhook_url",
                "drift_settings",
                "diagram_id",
                "webhook_url",
                crypto_box_for(secrets_key, "webhook"),
                True,
            )
        )
    if connection_key:
        done.append(
            await _reseal_column(
                db,
                "share_links.token_enc",
                "share_links",
                "id",
                "token_enc",
                crypto_box_for(connection_key, "share-link"),
                True,
            )
        )
        done.append(
            await _reseal_column(
                db,
                "saved_connections.password_enc",
                "saved_connections",
                "id",
                "password_enc",
                crypto_box_for(connection_key),
                True,
            )
        )
    return done
