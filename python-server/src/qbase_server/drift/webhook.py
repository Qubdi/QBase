"""Port of node-reference:server/src/drift/webhook.ts: the webhook a drift check tells about new drift.

The stored URL is encrypted (its path and query may hold a token), bound to the diagram it belongs to. A webhook is sent to
over https (plain http only to a host the allow-list names), through the same private-address guard as database connections,
connecting to the address that was checked, with redirects never followed."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import SplitResult, urlsplit

import httpx

from qbase_server.introspect.crypto_box import CryptoBox, is_sealed
from qbase_server.introspect.net_guard import (
    ForbiddenTargetError,
    LookupAll,
    _is_ip,
    matches_ip_entry,
    resolve_allowed_target,
)

# what a report says when the host is not allowed or does not resolve
WEBHOOK_HOST_REFUSED = "host not allowed"
# what a report says when the connection could not be made or broke
WEBHOOK_CONNECTION_FAILED = "connection failed"

# how long the connection may sit silent (seconds in the httpx timeout); a server that keeps trickling bytes resets it
WEBHOOK_TIMEOUT_MS = 5000
# how long a whole request may take, trickling or not
WEBHOOK_DEADLINE_MS = 15_000


def seal_webhook_url(box: CryptoBox, diagram_id: str, url: str) -> str:
    """The stored form of a webhook URL: encrypted, bound to the diagram it belongs to."""
    return box.encrypt(url, diagram_id)


def open_webhook_url(box: CryptoBox | None, diagram_id: str, stored: str) -> str | None:
    """Reads a stored webhook URL; rows saved before encryption hold the plain URL."""
    if not is_sealed(stored):
        return stored
    if box is None:
        return None
    try:
        return box.decrypt(stored, diagram_id)
    except Exception:
        return None


def host_of(url: str) -> str | None:
    """`new URL(url).host`: the host and, when it is not the scheme's default, the port."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        if not host:
            return None
        port = parts.port
    except ValueError:
        return None
    shown = f"[{host}]" if ":" in host else host
    default = {"http": 80, "https": 443}.get(parts.scheme)
    return shown if port is None or port == default else f"{shown}:{port}"


def webhook_host(box: CryptoBox | None, diagram_id: str, stored: str | None) -> str | None:
    """Where a stored webhook points, without the path or query that may carry a token."""
    if not stored:
        return None
    url = open_webhook_url(box, diagram_id, stored)
    return host_of(url) if url else None


def _host_allow_listed(hostname: str, allow: Sequence[str]) -> bool:
    """True when the allow-list names this host: the exact name, or an address an entry covers."""
    host = re.sub(r"^\[(.*)\]$", r"\1", hostname).lower()
    return any(
        ("/" not in entry and entry.lower() == host) or (_is_ip(host) and matches_ip_entry(host, entry))
        for entry in allow
    )


def parse_webhook_url(raw: str, allow: Sequence[str] | None = None) -> dict[str, Any]:
    """https, or http only to a host the webhook allow-list names (a service on the private network that has no certificate);
    no credentials in the URL. The URL can carry a token and the body drift details, so they do not cross a network
    unencrypted by default. Returns {"url": parsed} or {"error": text}."""
    allow = allow or []
    if not re.match(r"^[A-Za-z][A-Za-z0-9+.\-]*:", raw.strip()):
        return {"error": "not a valid URL"}
    try:
        url: SplitResult = urlsplit(raw.strip())
        url.port  # noqa: B018  (a bad port raises here)
    except ValueError:
        return {"error": "not a valid URL"}
    if url.scheme not in ("http", "https"):
        return {"error": "must be an https URL"}
    if not url.hostname:
        return {"error": "not a valid URL"}
    if url.scheme == "http" and not _host_allow_listed(url.hostname, allow):
        return {"error": "must be an https URL (plain http is only for hosts in WEBHOOK_ALLOW_HOSTS)"}
    if url.username or url.password:
        return {"error": "must not contain credentials"}
    return {"url": url}


async def post_json(
    raw_url: str,
    payload: Any,
    *,
    allow: Sequence[str] = (),
    lookup: LookupAll | None = None,
    deadline_ms: float | None = None,
    on_failure: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """POSTs JSON to a webhook. The destination goes through the same private-address guard as database connections, and the
    request connects to the address that was checked (not to a fresh DNS answer). Redirects are never followed.

    Gives {"ok": True, "status"} on a 2xx, else {"ok": False, "status"?, "error"}; `on_failure` gets the real reason of a
    failure for the log, the result carries only a fixed text."""
    import json

    parsed = parse_webhook_url(raw_url, allow)
    if "error" in parsed:
        return {"ok": False, "error": parsed["error"]}
    url: SplitResult = parsed["url"]
    hostname = url.hostname or ""
    try:
        target = await resolve_allowed_target(hostname, allow, lookup)
    except Exception as err:
        # the reason (an address class, "did not resolve") names what is on the internal network: it goes to the log, the
        # report gets a fixed text
        if on_failure:
            on_failure(str(err) if isinstance(err, ForbiddenTargetError) else "host did not resolve")
        return {"ok": False, "error": WEBHOOK_HOST_REFUSED}

    body = json.dumps(payload, separators=(",", ":")).encode()
    address = f"[{target['address']}]" if target["family"] == 6 else target["address"]
    port = f":{url.port}" if url.port else ""
    path = (url.path or "/") + (f"?{url.query}" if url.query else "")
    # connect to the vetted address; TLS still verifies the hostname (the SNI name is the one in the URL)
    connect_url = f"{url.scheme}://{address}{port}{path}"
    headers = {
        "host": url.netloc.rsplit("@", 1)[-1],
        "content-type": "application/json",
        "user-agent": "QBase-drift/1",
    }
    timeout = WEBHOOK_TIMEOUT_MS / 1000
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(timeout), follow_redirects=False, trust_env=False) as client:
            response = await asyncio.wait_for(
                client.post(connect_url, content=body, headers=headers, extensions={"sni_hostname": hostname}),
                (deadline_ms if deadline_ms is not None else WEBHOOK_DEADLINE_MS) / 1000,
            )
    except TimeoutError, httpx.TimeoutException:
        if on_failure:
            on_failure("timed out")
        return {"ok": False, "error": "timed out"}
    except Exception as err:
        # a refused, reset or unreachable connection tells refused from filtered from down: only the log gets it
        if on_failure:
            # the deepest cause names what the system said (ECONNREFUSED, a reset...), the wrapper only says it failed
            root: BaseException = err
            while root.__cause__ is not None or root.__context__ is not None:
                root = root.__cause__ or root.__context__  # type: ignore[assignment]
            on_failure(f"{err} {type(root).__name__}: {root}"[:200])
        return {"ok": False, "error": WEBHOOK_CONNECTION_FAILED}
    return {"ok": 200 <= response.status_code < 300, "status": response.status_code}
