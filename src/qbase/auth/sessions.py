"""Port of node-reference:server/src/auth/sessions.ts: QBase's own sessions (the cookie, the rows, the lookups).

A session is a random token in a cookie; the database keeps only its SHA-256. A user has one live session at a time."""

from __future__ import annotations

import contextlib
import secrets
from base64 import urlsafe_b64encode
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from qbase.db.client import Db, Tx
from qbase.db.queries import DELETE_SESSIONS_OF_USER_SQL
from qbase.share.tokens import hash_token

SESSION_COOKIE = "qbase_session"

# The session cookie's name over https. The `__Host-` prefix makes a browser refuse the cookie unless it is Secure, set
# with Path=/ and has no Domain, so another site on a sibling subdomain cannot plant or replace it.
SECURE_SESSION_COOKIE = "__Host-qbase_session"

# A session's last_seen_at is rewritten at most this often, not on every request.
LAST_SEEN_SECONDS = 5 * 60

# The User-Agent kept per session; the column refuses anything longer.
MAX_USER_AGENT_LENGTH = 200


def is_secure_request(protocol: str, cookie_secure: bool | str) -> bool:
    """Whether a response to this request sets a Secure cookie: https as seen through TRUST_PROXY under
    COOKIE_SECURE=auto, else what COOKIE_SECURE says."""
    return protocol == "https" if cookie_secure == "auto" else bool(cookie_secure)


def session_token_of(cookies: Mapping[str, str] | None, secure: bool = False) -> str | None:
    """The session token a request carries. Over https only the `__Host-` cookie counts: the plain name can be planted
    by a sibling subdomain, which is what the prefix is there to stop, so honouring it would defeat the prefix. Over
    plain http the plain name is the only one there is."""
    cookies = cookies or {}
    if secure:
        return cookies.get(SECURE_SESSION_COOKIE)
    return cookies.get(SECURE_SESSION_COOKIE) or cookies.get(SESSION_COOKIE)


def _keep_user_agent(user_agent: str | None) -> str | None:
    return user_agent[:MAX_USER_AGENT_LENGTH] if user_agent else None


async def create_session(
    db: Db,
    user_id: str,
    days: int,
    user_agent: str | None = None,
    idp_refresh_seal: Callable[[str], str] | None = None,
) -> dict[str, Any]:
    """Starts a session. A user has one live session at a time: signing in ends every other session of the account, and
    lets go of the diagrams it was editing. It also records the sign-in on the user (last_login_at) and the browser's
    User-Agent on the session. `idp_refresh_seal` seals QAuth's refresh token for this sign-in, bound to the new session's id."""
    token = urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    expires_at = datetime.now(UTC) + timedelta(days=days)
    sid = hash_token(token)
    idp_refresh_enc = idp_refresh_seal(sid) if idp_refresh_seal else None
    async with db.transaction() as tx:
        # two sign-ins at once take turns, so exactly one session survives
        await tx.fetch("select id from users where id = CAST(:u AS uuid) for update", {"u": user_id})
        await tx.execute(DELETE_SESSIONS_OF_USER_SQL, {"u": user_id})
        await tx.execute("delete from diagram_locks where user_id = CAST(:u AS uuid)", {"u": user_id})
        await tx.execute("update users set last_login_at = now() where id = CAST(:u AS uuid)", {"u": user_id})
        await tx.execute(
            """
            insert into sessions (id, user_id, expires_at, user_agent, idp_refresh_enc, idp_checked_at)
            values (:id, CAST(:u AS uuid), :expires, :ua, :enc, CASE WHEN CAST(:enc AS text) IS NULL THEN NULL ELSE now() END)
            """,
            {
                "id": sid,
                "u": user_id,
                "expires": expires_at,
                "ua": _keep_user_agent(user_agent),
                "enc": idp_refresh_enc,
            },
        )
    return {"token": token, "expiresAt": expires_at}


async def get_session_user(db: Db, token: str | None, idle_seconds: int = 0) -> dict[str, Any] | None:
    """The signed-in user a session token stands for, or None. `idle_seconds`: a session unused this long is over,
    however far off its expiry is; 0 = no limit. Decided by the database's clock, in the query that finds the session."""
    if not token:
        return None
    sid = hash_token(token)
    row = await db.fetchrow(
        f"""
        select u.id::text as id, u.email, u.is_admin, u.must_change_password, u.mfa_enabled_at,
               (s.last_seen_at < now() - make_interval(secs => {LAST_SEEN_SECONDS})) as seen_long_ago
        from sessions s join users u on u.id = s.user_id
        where s.id = :sid and s.expires_at > :now and u.is_active = true
          and (CAST(:idle AS integer) <= 0 or s.last_seen_at > now() - make_interval(secs => CAST(:idle AS integer)))
        """,
        {"sid": sid, "now": datetime.now(UTC), "idle": idle_seconds},
    )
    if row is None:
        return None
    if row["seen_long_ago"]:
        # The condition is repeated so that requests arriving together write once. Failing to note when a session was
        # last used must not fail the request.
        with contextlib.suppress(Exception):
            await db.execute(
                f"""update sessions set last_seen_at = now() where id = :sid
                    and last_seen_at < now() - make_interval(secs => {LAST_SEEN_SECONDS})""",
                {"sid": sid},
            )
    return {
        "id": row["id"],
        "email": row["email"],
        "isAdmin": row["is_admin"],
        "mustChangePassword": row["must_change_password"],
        "mfaEnabled": row["mfa_enabled_at"] is not None,
    }


async def destroy_session(db: Db, token: str | None) -> None:
    if not token:
        return
    # the session and the locks go together: if letting go of the locks fails, the person is still signed in and can
    # try again, rather than signed out with diagrams still held
    async with db.transaction() as tx:
        ended = await tx.fetch(
            "delete from sessions where id = :sid returning user_id::text as user_id", {"sid": hash_token(token)}
        )
        # signing out lets go of the diagrams the user was editing
        for row in ended:
            await tx.execute("delete from diagram_locks where user_id = CAST(:u AS uuid)", {"u": row["user_id"]})


async def destroy_other_sessions(db: Db | Tx, user_id: str, except_token: str | None) -> int:
    """Drop every session of a user except the one identified by `except_token`. Returns how many live sessions it
    ended (one that had already expired and was waiting for the purge does not count)."""
    if except_token:
        ended = await db.fetch(
            "delete from sessions where user_id = CAST(:u AS uuid) and id <> :sid returning expires_at",
            {"u": user_id, "sid": hash_token(except_token)},
        )
    else:
        ended = await db.fetch(
            "delete from sessions where user_id = CAST(:u AS uuid) returning expires_at", {"u": user_id}
        )
        # nobody is left to renew the diagrams that user was editing
        await db.execute("delete from diagram_locks where user_id = CAST(:u AS uuid)", {"u": user_id})
    now = datetime.now(UTC)
    return sum(1 for s in ended if s["expires_at"] > now)
