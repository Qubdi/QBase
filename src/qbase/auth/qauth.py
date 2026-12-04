"""Port of node-reference:server/src/auth/qauth.ts: QBase's side of QAuth, the calls this server makes to QAuth's REST API on behalf
of its own sign-in screens. QAuth knows who the person is (passwords, two-factor, resets); what a person may do in QBase
stays QBase's own (its admins, project and diagram access), keyed on QAuth's person id.

QAuth throttles by client address, and this server is the client it sees: it is told the browser's address in
X-Forwarded-For, which QAuth believes only from the proxies it trusts (QAUTH_TRUSTED_PROXIES there). A call that is not
given the address uses the one of the request being served (`request_context.client_ip`)."""

from __future__ import annotations

import json
from http.cookiejar import DefaultCookiePolicy
from typing import Any

import httpx

from qbase.lib.request_context import client_ip as client_ip_var

Tokens = dict[str, Any]


class QauthError(Exception):
    """QAuth refused, or could not be asked. `code` is QAuth's error code; `status` its HTTP status (0: no answer)."""

    def __init__(
        self, status: int, code: str, retry_after: float | None = None, extra: dict[str, Any] | None = None
    ) -> None:
        super().__init__(f"QAuth answered {status} {code}")
        self.status = status
        self.code = code
        self.retry_after = retry_after
        self.extra = extra

    @property
    def refused(self) -> bool:
        """a person's mistake (wrong password, bad code, locked out), not a fault"""
        return 400 <= self.status < 500 and self.status != 404


class Reply:
    def __init__(self, status: int, body: dict[str, Any], retry_after: float | None) -> None:
        self.status = status
        self.body = body
        self.retry_after = retry_after


def _fail(r: Reply) -> Any:
    err = r.body.get("error")
    err = err if isinstance(err, dict) else {}
    code = err.get("code")
    raise QauthError(r.status, code if isinstance(code, str) else "error", r.retry_after, err)


def _tokens_of(b: dict[str, Any]) -> Tokens:
    if not isinstance(b.get("access_token"), str):
        raise QauthError(502, "bad_answer")
    refresh = b.get("refresh_token")
    return {
        "accessToken": b["access_token"],
        "refreshToken": refresh if isinstance(refresh, str) else None,
        "mustChangePassword": b.get("must_change_password") is True,
        "mfaEnrollmentRequired": b.get("mfa_enrollment_required") is True,
    }


def _login_of(r: Reply) -> dict[str, Any]:
    if r.status != 200:
        _fail(r)
    ticket = r.body.get("mfa_ticket")
    if r.body.get("status") == "mfa_required" and isinstance(ticket, str):
        return {"kind": "mfa", "ticket": ticket}
    return {"kind": "ok", "tokens": _tokens_of(r.body)}


class QauthClient:
    def __init__(
        self,
        qauth_url: str,
        qauth_client_id: str,
        timeout: float = 10.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not qauth_url or not qauth_client_id:
            raise ValueError("QBase needs QAUTH_URL and QAUTH_CLIENT_ID")
        self.base = qauth_url
        self.client_id = qauth_client_id
        self._http = httpx.AsyncClient(timeout=timeout, follow_redirects=False, transport=transport)
        # QAuth's refresh cookie is for browsers: kept and sent back, it would make QAuth treat a bearer call as a cookie
        # one and ask for a CSRF token (Node's fetch has no cookie jar either)
        self._http.cookies.jar.set_policy(DefaultCookiePolicy(allowed_domains=[]))

    async def close(self) -> None:
        await self._http.aclose()

    async def _call(
        self,
        method: str,
        path: str,
        *,
        body: Any = None,
        bearer: str | None = None,
        ip: str | None = None,
    ) -> Reply:
        headers = {"accept": "application/json"}
        content: bytes | None = None
        if body is not None:
            headers["content-type"] = "application/json"
            content = json.dumps(body, separators=(",", ":")).encode()
        if bearer:
            headers["authorization"] = f"Bearer {bearer}"
        ip = ip or client_ip_var.get()
        if ip:
            headers["x-forwarded-for"] = ip
        try:
            res = await self._http.request(method, f"{self.base}/auth{path}", headers=headers, content=content)
        except httpx.HTTPError as err:
            raise QauthError(0, "unreachable") from err
        parsed: dict[str, Any] = {}
        try:
            value = json.loads(res.text) if res.text else {}
            parsed = value if isinstance(value, dict) else {}
        except ValueError as err:
            if res.is_success:
                raise QauthError(502, "bad_answer") from err
        try:
            retry = float(res.headers.get("retry-after", ""))
        except ValueError:
            retry = 0.0
        retry_after = (int(retry) if retry.is_integer() else retry) if retry > 0 and retry != float("inf") else None
        return Reply(res.status_code, parsed, retry_after)

    async def login(self, email: str, password: str, ip: str | None = None) -> dict[str, Any]:
        return _login_of(
            await self._call(
                "POST", "/login", body={"email": email, "password": password, "client_id": self.client_id}, ip=ip
            )
        )

    async def verify_mfa(self, ticket: str, code: str, ip: str | None = None) -> Tokens:
        out = _login_of(await self._call("POST", "/mfa/verify", body={"ticket": ticket, "code": code}, ip=ip))
        if out["kind"] != "ok":
            raise QauthError(502, "bad_answer")
        tokens: Tokens = out["tokens"]
        return tokens

    async def refresh(self, refresh_token: str, ip: str | None = None) -> Tokens:
        r = await self._call("POST", "/refresh", body={"refresh_token": refresh_token}, ip=ip)
        if r.status != 200:
            _fail(r)
        return _tokens_of(r.body)

    async def me(self, access_token: str) -> dict[str, Any]:
        r = await self._call("GET", "/me", bearer=access_token)
        if r.status != 200:
            _fail(r)
        u = r.body.get("user")
        if not isinstance(u, dict) or not isinstance(u.get("id"), str) or not isinstance(u.get("email"), str):
            raise QauthError(502, "bad_answer")
        name = u.get("display_name")
        return {
            "id": u["id"],
            "email": u["email"].lower(),
            "displayName": name if isinstance(name, str) else "",
            "emailVerified": u.get("email_verified") is True,
        }

    async def logout(self, access_token: str) -> None:
        r = await self._call("POST", "/logout", bearer=access_token)
        # already signed out there is the result that was asked for
        if r.status not in (204, 200, 401):
            _fail(r)

    async def change_password(
        self, access_token: str, current_password: str, new_password: str, mfa_code: str | None = None
    ) -> None:
        body: dict[str, Any] = {"current_password": current_password, "new_password": new_password}
        if mfa_code is not None:
            body["mfa_code"] = mfa_code
        r = await self._call("POST", "/change-password", bearer=access_token, body=body)
        if r.status not in (204, 200):
            _fail(r)

    async def step_up(self, access_token: str, password: str, code: str | None = None) -> None:
        body: dict[str, Any] = {"password": password}
        if code is not None:
            body["mfa_code"] = code
        r = await self._call("POST", "/step-up", bearer=access_token, body=body)
        if r.status not in (200, 204):
            _fail(r)

    async def invite_person(self, access_token: str) -> str:
        """A single-use invitation to QBase's pool, made as the signed-in administrator (who must have stepped up and
        be an administrator of the app there). Returns its token; QAuth does not send an email."""
        r = await self._call(
            "POST",
            f"/admin/projects/{self.client_id}/invitations",
            bearer=access_token,
            body={"send_email": False, "max_uses": 1, "ttl_days": 1},
        )
        if r.status not in (200, 201):
            _fail(r)
        token = r.body.get("token")
        if not isinstance(token, str) or not token:
            raise QauthError(502, "bad_answer")
        return token

    async def register_person(self, invitation: str, email: str, password: str) -> dict[str, Any]:
        """Makes the account the invitation is for, with the password the administrator chose."""
        r = await self._call("POST", "/register", body={"token": invitation, "email": email, "password": password})
        if r.status not in (200, 201):
            _fail(r)
        if not isinstance(r.body.get("id"), str):
            raise QauthError(502, "bad_answer")
        return {"id": r.body["id"], "email": str(r.body.get("email") or email).lower()}


def create_qauth_client(*, qauth_url: str, qauth_client_id: str) -> QauthClient:
    return QauthClient(qauth_url, qauth_client_id)
