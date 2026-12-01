"""What the server does once at start, after the migrations (port of server/src/startup.ts; the re-sealing of old
secrets comes with the crypto box, step 3.9)."""

from __future__ import annotations

import psycopg


def announce_first_administrator(database_url: str) -> None:
    """On an empty server the first person to sign in through QAuth becomes the administrator: say so."""
    with psycopg.connect(database_url, autocommit=True) as conn:
        empty = conn.execute("select not exists (select 1 from users)").fetchone()
    if empty and empty[0]:
        print("No account exists yet: the first person to sign in through QAuth becomes the administrator.", flush=True)
