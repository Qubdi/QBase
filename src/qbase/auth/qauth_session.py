"""Port of node-reference:server/src/auth/qauth-session.ts: what happens between QAuth saying who the person is and QBase's own
session. QBase's roles stay QBase's."""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

from fastapi.responses import JSONResponse

from qbase.audit.audit import audit
from qbase.auth.qauth import QauthClient, QauthError
from qbase.auth.sessions import destroy_session
from qbase.config import Config
from qbase.db.client import Db
from qbase.introspect.crypto_box import crypto_box_for
from qbase.lib.pg_errors import is_unique_violation
from qbase.share.tokens import hash_token

# how often a session asks QAuth whether the person is still signed in there
QAUTH_CHECK_SECONDS = 5 * 60

# the same lock the first-run sign-up takes, so two first sign-ins cannot both become admin
FIRST_USER_LOCK = 7_301_001

PURPOSE = "qauth-refresh"

# After QAuth could not be asked (down, slow, 5xx), requests do not ask again for this long: each would otherwise wait out
# the whole call timeout before QBase carries on without an answer.
QAUTH_RETRY_SECONDS = 30

# one refresh at a time per session: QAuth rotates the refresh token, and a second call with the token already used reads
# as a replay (QAuth revokes the session at the fifth). Entries live only while somebody holds or awaits the lock.
_refresh_locks: dict[str, list[Any]] = {}


@asynccontextmanager
async def _single_flight(sid: str) -> AsyncIterator[None]:
    entry = _refresh_locks.get(sid)
    if entry is None:
        entry = _refresh_locks[sid] = [asyncio.Lock(), 0]
    entry[1] += 1
    try:
        async with entry[0]:
            yield
    finally:
        entry[1] -= 1
        if entry[1] == 0 and _refresh_locks.get(sid) is entry:
            del _refresh_locks[sid]


def _qauth_backing_off(qauth: QauthClient) -> bool:
    return time.monotonic() < getattr(qauth, "down_until", 0.0)


def _note_qauth_failure(qauth: QauthClient) -> None:
    with contextlib.suppress(AttributeError):
        qauth.down_until = time.monotonic() + QAUTH_RETRY_SECONDS  # type: ignore[attr-defined]


def seal_refresh(secrets_key: str, token: str, sid: str | None = None) -> str:
    """Seals QAuth's refresh token, bound to the id of the session that holds it (v3) so it opens nowhere else."""
    return crypto_box_for(secrets_key, PURPOSE).encrypt(token, sid)


def open_refresh(secrets_key: str, sealed: str, sid: str | None = None) -> str:
    """Opens a sealed refresh token. Values sealed before the binding (v1, v2) open without the session id."""
    return crypto_box_for(secrets_key, PURPOSE).decrypt(sealed, sid)


async def account_for_person(db: Db, person: dict[str, Any], admin_email: str = "") -> dict[str, Any]:
    """The QBase account of a person QAuth vouches for: found by QAuth's person id; else an existing local account with
    the same address that QAuth has verified (linked, so its projects and diagrams carry over); else a new one. With
    `admin_email` set, a new account is an administrator only if it has that address (nobody else, however early they
    sign in); with it empty, the very first person to sign in becomes QBase's administrator.

    Returns {"ok": True, "userId", "isActive"} or {"ok": False, "error": "account_exists"}."""
    try:
        async with db.transaction() as tx:
            await tx.execute("select pg_advisory_xact_lock(:k)", {"k": FIRST_USER_LOCK})
            by_sub = await tx.fetchrow(
                "select id::text as id, email, is_active from users where qauth_sub = :sub", {"sub": person["id"]}
            )
            if by_sub:
                if by_sub["email"] != person["email"]:
                    # QAuth is where the address is kept; follow it unless another account holds it
                    clash = await tx.fetchrow(
                        "select id from users where lower(email) = lower(:e)", {"e": person["email"]}
                    )
                    if not clash:
                        await tx.execute(
                            "update users set email = :e where id = CAST(:id AS uuid)",
                            {"e": person["email"], "id": by_sub["id"]},
                        )
                return {"ok": True, "userId": by_sub["id"], "isActive": by_sub["is_active"]}
            by_email = await tx.fetchrow(
                "select id::text as id, is_active, qauth_sub from users where lower(email) = lower(:e)",
                {"e": person["email"]},
            )
            if by_email:
                # an unverified address is not proof of who holds it: do not hand an existing account to whoever
                # registered the address at QAuth first
                if by_email["qauth_sub"] is not None or not person["emailVerified"]:
                    return {"ok": False, "error": "account_exists"}
                await tx.execute(
                    "update users set qauth_sub = :sub where id = CAST(:id AS uuid)",
                    {"sub": person["id"], "id": by_email["id"]},
                )
                await audit(
                    tx,
                    user_id=by_email["id"],
                    action="user.update",
                    meta={"targetUserId": by_email["id"], "linkedQauth": True},
                )
                return {"ok": True, "userId": by_email["id"], "isActive": by_email["is_active"]}
            if admin_email:
                make_admin = bool(person["emailVerified"]) and person["email"].strip().lower() == admin_email
            else:
                make_admin = await tx.fetchrow("select id from users limit 1") is None
            created = await tx.fetchrow(
                """insert into users (email, password_hash, qauth_sub, is_admin) values (:e, NULL, :sub, :admin)
                   returning id::text as id, is_active""",
                {"e": person["email"], "sub": person["id"], "admin": make_admin},
            )
            assert created is not None
            # written with the account, so an administrator made by first sign-in always leaves a row
            await audit(
                tx,
                user_id=created["id"],
                action="user.create",
                meta={"targetUserId": created["id"], "isAdmin": make_admin, "via": "qauth"},
            )
            return {"ok": True, "userId": created["id"], "isActive": created["is_active"]}
    except Exception as err:
        if is_unique_violation(err):
            return {"ok": False, "error": "account_exists"}
        raise


def reply_for_qauth_error(err: BaseException) -> JSONResponse:
    """QAuth's error, as the answer QBase's own sign-in screens already know how to show."""
    if not isinstance(err, QauthError):
        raise err
    if err.status == 0 or err.status >= 500:
        return JSONResponse({"error": "auth_unavailable"}, status_code=503)
    if err.status == 429 or err.code in ("too_many_attempts", "account_locked"):
        headers = {"retry-after": str(err.retry_after)} if err.retry_after else None
        return JSONResponse({"error": "too_many_attempts"}, status_code=429, headers=headers)
    if err.code in ("invalid_credentials", "invalid_token"):
        return JSONResponse({"error": "invalid_credentials"}, status_code=401)
    status = 401 if err.status == 401 else 400 if err.status == 404 else err.status
    return JSONResponse({"error": err.code}, status_code=status)


async def qauth_session_alive(db: Db, config: Config, qauth: QauthClient, token: str) -> bool:
    """Whether the QAuth sign-in behind a QBase session is still alive, asked at most every few minutes: a refresh
    (which also keeps that sign-in alive there). QAuth saying no (signed out there, password changed, person disabled)
    ends the session here too. Being unable to ask changes nothing: QBase stays usable while QAuth is down, and asks
    again on the next request."""
    sid = hash_token(token)
    if await _check_due(db, sid) is None:
        return True  # not a QAuth session (a local one), or checked lately
    if _qauth_backing_off(qauth):
        return True
    async with _single_flight(sid):
        # the one that held the lock before may have done the check (and rotated the token) already
        row = await _check_due(db, sid)
        if row is None:
            return True
        if _qauth_backing_off(qauth):
            return True
        try:
            refresh_token = open_refresh(config.secrets_key, row["sealed"], sid)
        except Exception:
            # a sealed token this key cannot open can never be checked: the sign-in is dead, not merely unchecked
            await destroy_session(db, token)
            return False
        try:
            tokens = await qauth.refresh(refresh_token)
            await db.execute(
                """update sessions set idp_checked_at = now(),
                       idp_refresh_enc = COALESCE(CAST(:enc AS text), idp_refresh_enc)
                   where id = :id""",
                {
                    "id": sid,
                    "enc": seal_refresh(config.secrets_key, tokens["refreshToken"], sid)
                    if tokens.get("refreshToken")
                    else None,
                },
            )
            return True
        except Exception as err:
            if isinstance(err, QauthError) and err.refused:
                await destroy_session(db, token)
                return False
            _note_qauth_failure(qauth)
            return True


async def _check_due(db: Db, sid: str) -> dict[str, Any] | None:
    """The session's sealed refresh token if it is a QAuth session whose check is due, else None."""
    row = await db.fetchrow(
        "select idp_refresh_enc as sealed, idp_checked_at as checked from sessions where id = :id", {"id": sid}
    )
    if not row or not row["sealed"]:
        return None
    checked = row["checked"]
    due = checked is None or (datetime.now(UTC) - checked).total_seconds() >= QAUTH_CHECK_SECONDS
    return row if due else None


async def qauth_access_for(db: Db, config: Config, qauth: QauthClient, token: str) -> dict[str, Any] | None:
    """A fresh QAuth access token for the person behind a session (to call QAuth for them), or None."""
    sid = hash_token(token)
    async with _single_flight(sid):
        row = await db.fetchrow("select idp_refresh_enc as sealed from sessions where id = :id", {"id": sid})
        if not row or not row["sealed"]:
            return None
        tokens: dict[str, Any] = await qauth.refresh(open_refresh(config.secrets_key, row["sealed"], sid))
        if tokens.get("refreshToken"):
            await db.execute(
                "update sessions set idp_refresh_enc = :enc, idp_checked_at = now() where id = :id",
                {"enc": seal_refresh(config.secrets_key, tokens["refreshToken"], sid), "id": sid},
            )
        return tokens
