"""Port of node-reference:server/src/auth/step-up.ts: asks the signed-in person for their own password, and for a code when their QAuth
account has a second step, before something that takes over another account. A stolen session alone then cannot do it.
QAuth checks both on the person's sign-in there; QBase counts the wrong ones against a lockout."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from qbase.audit.audit import audit
from qbase.auth.guards import AuthGuards
from qbase.auth.qauth import QauthClient, QauthError
from qbase.auth.qauth_session import qauth_access_for
from qbase.auth.sessions import is_secure_request, session_token_of
from qbase.config import Config
from qbase.db.client import Db


class StepUpFields(BaseModel):
    """What a request sends to prove the signed-in person is really the one asking (mix into a request model)."""

    adminPassword: str | None = Field(default=None, max_length=200)
    # a code from the authenticator app, or one recovery code
    adminCode: str | None = Field(default=None, max_length=40)


StepUp = Callable[[Request, str, StepUpFields | Any], Awaitable[JSONResponse | None]]


def create_step_up(*, db: Db, config: Config, guards: AuthGuards, qauth: QauthClient) -> StepUp:
    """Returns a function that answers the request itself (the response) when it is not satisfied, and None when it is:
    go on. `step_up_required` (nothing sent) is not counted as a failure."""

    async def step_up(request: Request, user_id: str, data: Any) -> JSONResponse | None:
        password = getattr(data, "adminPassword", None)
        code = getattr(data, "adminCode", None)
        if password is None or password == "":
            return JSONResponse({"error": "step_up_required"}, status_code=403)
        key = f"password:{user_id}"
        locked = await guards.locked(key)
        if locked is not None:
            return locked
        token = session_token_of(request.cookies, is_secure_request(request.state.protocol, config.cookie_secure))
        try:
            fresh = await qauth_access_for(db, config, qauth, token) if token else None
            if not fresh:
                return JSONResponse({"error": "unauthorized"}, status_code=401)
            await qauth.step_up(fresh["accessToken"], password, code)
        except Exception as err:
            if isinstance(err, QauthError) and err.refused:
                if err.code in ("mfa_code_required", "mfa_required"):
                    return JSONResponse({"error": "mfa_code_required"}, status_code=403)
                if err.code in ("invalid_code", "invalid_mfa_code"):
                    await guards.failures.record_failure(key)
                    await audit(db, user_id=user_id, action="mfa.failed")
                    return JSONResponse({"error": "invalid_code"}, status_code=403)
                await guards.failures.record_failure(key)
                await audit(db, user_id=user_id, action="user.password_check_failed")
                return JSONResponse({"error": "wrong_password"}, status_code=403)
            return JSONResponse({"error": "auth_unavailable"}, status_code=503)
        await guards.failures.reset(key)
        # the QAuth sign-in that just stepped up: a call made next with it is allowed what needs a recent step-up
        request.state.qauth_access = fresh["accessToken"]
        return None

    return step_up
