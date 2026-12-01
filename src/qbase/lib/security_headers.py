"""Headers every API response carries (port of node-reference:server/src/lib/security-headers.ts): it returns JSON, never a page,
so framing and sniffing are forbidden and a browser that renders a response runs nothing from it."""

from __future__ import annotations

API_SECURITY_HEADERS: dict[str, str] = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "no-referrer",
    "content-security-policy": "default-src 'none'; frame-ancestors 'none'",
}

# two years, as hstspreload.org asks; sent only where the connection is https
HSTS_VALUE = "max-age=63072000; includeSubDomains"


def hsts_headers(protocol: str, cookie_secure: bool | str) -> dict[str, str]:
    """The Strict-Transport-Security header for a response, or none. A browser ignores it over plain http, so it goes
    out only when the request came in over https (as seen through TRUST_PROXY) or COOKIE_SECURE says the site is https."""
    return {"strict-transport-security": HSTS_VALUE} if protocol == "https" or cookie_secure is True else {}
