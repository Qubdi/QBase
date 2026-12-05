"""Port of node-reference:server/src/auth/routes.ts: sign-in is QAuth's. It checks the password, the lockout and the second step; QBase
asks, then opens its own session for the person's account (see qauth.py and qauth_session.py)."""

from __future__ import annotations

import contextlib
import re
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from qbase.audit.audit import audit
from qbase.auth.hook import (
    address_limit,
    clear_cookie_header,
    cookie_secure,
    current_user,
    json_with_cookie,
    require_user,
    session_token,
)
from qbase.auth.qauth import QauthError
from qbase.auth.qauth_session import (
    account_for_person,
    qauth_access_for,
    reply_for_qauth_error,
    seal_refresh,
)
from qbase.auth.sessions import (
    SECURE_SESSION_COOKIE,
    SESSION_COOKIE,
    create_session,
    destroy_other_sessions,
    destroy_session,
)
from qbase.lib.request_body import body_of
from qbase.lib.safe_error import safe_error

# zod's email pattern, as the Node server validated with
_EMAIL = re.compile(
    r"(?:[A-Za-z0-9_'+\-]+\.)*[A-Za-z0-9_'+\-]*[A-Za-z0-9_+-]@(?:[A-Za-z0-9][A-Za-z0-9\-]*\.)+[A-Za-z]{2,}"
)


class SignIn(BaseModel):
    email: str
    password: str = Field(min_length=1, max_length=200)

    @field_validator("email", mode="before")
    @classmethod
    def _email(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        text = value.strip().lower()
        # 254 is the longest address there is
        if len(text) > 254 or not _EMAIL.fullmatch(text):
            raise ValueError("Invalid email address")
        return text


class MfaStep(BaseModel):
    challenge: str = Field(max_length=4096)
    code: str | None = Field(default=None, max_length=64)
    recoveryCode: str | None = Field(default=None, max_length=64)


class ChangePassword(BaseModel):
    currentPassword: str = Field(max_length=200)
    newPassword: str = Field(max_length=200)
    # with a second step at QAuth, changing the password needs a code (or a recovery code)
    code: str | None = Field(default=None, max_length=20)
    recoveryCode: str | None = Field(default=None, max_length=40)


def auth_router(auth_rate_limit: int) -> APIRouter:
    router = APIRouter()
    # per client address
    limit = Depends(address_limit(auth_rate_limit))

    async def finish_sign_in(request: Request, tokens: dict[str, Any]) -> JSONResponse:
        """QAuth vouched for the person: open QBase's own session for their account."""
        app = request.app
        person = await app.qauth.me(tokens["accessToken"])
        found = await account_for_person(app.db, person, app.config.admin_email)

        async def withdraw() -> None:
            with contextlib.suppress(Exception):
                await app.qauth.logout(tokens["accessToken"])

        if not found["ok"]:
            await withdraw()
            return JSONResponse({"error": found["error"]}, status_code=403)
        if not found["isActive"]:
            # a disabled account is answered like a wrong password
            await withdraw()
            return JSONResponse({"error": "invalid_credentials"}, status_code=401)
        session = await create_session(
            app.db,
            found["userId"],
            app.config.session_days,
            request.headers.get("user-agent"),
            (lambda sid: seal_refresh(app.config.secrets_key, tokens["refreshToken"], sid))
            if tokens.get("refreshToken")
            else None,
        )
        await audit(app.db, user_id=found["userId"], action="user.sign_in")
        user = await app.db.fetchrow(
            "select id::text as id, email, is_admin from users where id = CAST(:id AS uuid)", {"id": found["userId"]}
        )
        assert user is not None
        # forced password changes and local two-step are gone; the editor still reads both
        body = {
            "id": user["id"],
            "email": user["email"],
            "isAdmin": user["is_admin"],
            "mustChangePassword": False,
            "mfaEnabled": False,
        }
        return json_with_cookie(body, session["token"], session["expiresAt"], cookie_secure(request))

    # what the editor asks before it shows a sign-in: there is no first-run form, the first person to sign in through
    # QAuth becomes the administrator
    @router.get("/setup-status", dependencies=[limit])
    async def setup_status() -> dict[str, Any]:
        return {
            "needsSetup": False,
            "setupTokenRequired": False,
            "setupTokenConfigured": True,
            "passwordMinLength": 0,
            "mfaAvailable": False,
            "authProvider": "qauth",
        }

    # people are made at QAuth (an invitation or its sign-up); QBase has no sign-up of its own
    @router.post("/register", dependencies=[limit])
    async def register() -> JSONResponse:
        return JSONResponse({"error": "signup_disabled"}, status_code=403)

    # the second step of a QAuth sign-in: the ticket QAuth gave, and the code
    @router.post("/login/mfa", dependencies=[limit])
    async def login_mfa(request: Request) -> JSONResponse:
        body = await body_of(request, MfaStep)
        try:
            tokens = await request.app.qauth.verify_mfa(body.challenge, body.code or body.recoveryCode or "")
            return await finish_sign_in(request, tokens)
        except QauthError as err:
            if err.status in (401, 403):
                code = "invalid_challenge" if err.code == "invalid_ticket" else "invalid_code"
                return JSONResponse({"error": code}, status_code=401)
            return reply_for_qauth_error(err)

    @router.post("/login", dependencies=[limit])
    async def login(request: Request) -> JSONResponse:
        body = await body_of(request, SignIn)
        # QAuth checks the password, the lockout and the second step; QBase only asks
        try:
            result = await request.app.qauth.login(body.email, body.password, request.state.client_ip)
            if result["kind"] == "mfa":
                return JSONResponse({"mfaRequired": True, "challenge": result["ticket"]})
            return await finish_sign_in(request, result["tokens"])
        except QauthError as err:
            return reply_for_qauth_error(err)

    @router.post("/logout", dependencies=[limit])
    async def logout(request: Request) -> JSONResponse:
        app = request.app
        user = current_user(request)
        # a call with no live session signs nobody out, so it leaves no row
        if user:
            await audit(app.db, user_id=user["id"], action="user.logout")
        token = session_token(request)
        if token:
            # sign out at QAuth too, so the person is not still signed in there
            try:
                fresh = await qauth_access_for(app.db, app.config, app.qauth, token)
                if fresh:
                    await app.qauth.logout(fresh["accessToken"])
            except Exception as err:
                request.state.log.warn({"err": safe_error(err)}, "QAuth did not confirm the sign-out")
        await destroy_session(app.db, token)
        secure = cookie_secure(request)
        response = JSONResponse({"ok": True})
        response.headers.append("set-cookie", clear_cookie_header(SESSION_COOKIE, secure))
        if secure:
            response.headers.append("set-cookie", clear_cookie_header(SECURE_SESSION_COOKIE, secure))
        return response

    @router.get("/me")
    async def me(request: Request) -> dict[str, Any]:
        user = require_user(request)
        # forced password changes and local two-step are gone; the editor still reads both
        return {**user, "mustChangePassword": False, "mfaEnabled": False}

    @router.post("/change-password", dependencies=[limit])
    async def change_password(request: Request) -> JSONResponse:
        app = request.app
        user = require_user(request)
        body = await body_of(request, ChangePassword)
        # the password is QAuth's: it checks the old one, the rules and the second step
        token = session_token(request)
        try:
            fresh = await qauth_access_for(app.db, app.config, app.qauth, token) if token else None
            if not fresh:
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            code = body.code if body.code is not None else body.recoveryCode
            if code is None:
                await app.qauth.change_password(fresh["accessToken"], body.currentPassword, body.newPassword)
            else:
                await app.qauth.change_password(fresh["accessToken"], body.currentPassword, body.newPassword, code)
        except QauthError as err:
            if err.code == "invalid_credentials":
                await audit(app.db, user_id=user["id"], action="user.password_check_failed")
                return JSONResponse({"error": "wrong_password"}, status_code=403)
            if err.code in ("weak_password", "breached_password"):
                extra = {k: v for k, v in (err.extra or {}).items() if k != "code"}
                return JSONResponse({"error": err.code, **extra}, status_code=400)
            return reply_for_qauth_error(err)
        await destroy_other_sessions(app.db, user["id"], token)
        await audit(app.db, user_id=user["id"], action="user.password_change")
        return JSONResponse({"ok": True})

    return router
