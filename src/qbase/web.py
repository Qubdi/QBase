"""Serves the built editor (port of node-reference:server/src/web.ts): files as they are, /config.js pointing the editor at this
server's own API, and index.html for any other page (the editor does its own routing). A missing file under /assets/
is a 404, not index.html: a stale asset URL must not get HTML where a script was expected."""

from __future__ import annotations

import base64
import mimetypes
import secrets
from pathlib import Path

from fastapi import APIRouter, Request, Response
from fastapi.responses import FileResponse, JSONResponse

from qbase.lib.security_headers import API_SECURITY_HEADERS, hsts_headers

# where the API lives when this server also serves the editor
API_PREFIX = "/api"

# what index.html holds where the page's style nonce goes (see send_index)
CSP_NONCE_PLACEHOLDER = "__CSP_NONCE__"

# the one <style> that vaul (the mobile drawer) adds when it loads, which has no way to carry a nonce: allowed by its
# hash instead (the SHA-256 of the CSS text in node_modules/vaul/dist/index.mjs; the web test recomputes it)
VAUL_STYLE_HASH = "sha256-YIjArHm2rkb5J7hX9lUM1bnQ3Kp61MTfluMGkuyKwDw="

# SHA-256 of the empty string: vaul and other libraries append an empty <style> and fill it a moment later; an empty
# style styles nothing, so allowing it costs nothing
EMPTY_STYLE_HASH = "sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU="

CONFIG_JS = f'window.env = {{ QUBDI_BACKEND_URL: "{API_PREFIX}" }};'


def web_content_security_policy(nonce: str | None = None) -> str:
    """The policy of an editor page. A <style> element needs this page's nonce (or the vaul hash), so an injected
    <style> does nothing; a style="" attribute stays allowed. The editor talks to this same origin, so connect-src
    is 'self'. Without a nonce (files, errors) only 'self' and the hashes apply."""
    elem = " ".join(
        ["'self'", *([f"'nonce-{nonce}'"] if nonce else []), f"'{VAUL_STYLE_HASH}'", f"'{EMPTY_STYLE_HASH}'"]
    )
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self'",
            f"style-src {elem}",
            f"style-src-elem {elem}",
            "style-src-attr 'unsafe-inline'",
            "img-src 'self' data: blob:",
            "font-src 'self'",
            "connect-src 'self'",
            "worker-src 'self' blob:",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


# headers on every page and file of the editor (the API sets its own, stricter ones)
WEB_SECURITY_HEADERS: dict[str, str] = {
    "content-security-policy": web_content_security_policy(),
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
}


def is_api_path(url: str) -> bool:
    return url == API_PREFIX or url.startswith((f"{API_PREFIX}/", f"{API_PREFIX}?"))


def not_found(method: str, path: str) -> dict[str, object]:
    """Fastify's body for an unknown route."""
    return {"message": f"Route {method}:{path} not found", "error": "Not Found", "statusCode": 404}


def _inside(root: Path, candidate: Path) -> bool:
    try:
        candidate.relative_to(root)
        return True
    except ValueError:
        return False


def web_router(root: str, cookie_secure: bool | str = "auto") -> APIRouter:
    """Routes for /config.js, / and every other path. Mount it after the API's routes: its catch-all answers the rest."""
    base = Path(root).resolve()
    index_file = base / "index.html"
    router = APIRouter()

    def send_index() -> Response:
        nonce = base64.b64encode(secrets.token_bytes(16)).decode()
        html = index_file.read_text(encoding="utf8").replace(CSP_NONCE_PLACEHOLDER, nonce)
        return Response(
            html,
            media_type="text/html; charset=utf-8",
            headers={"cache-control": "no-cache", "content-security-policy": web_content_security_policy(nonce)},
        )

    @router.get("/config.js", include_in_schema=False)
    async def config_js() -> Response:
        return Response(
            CONFIG_JS, media_type="application/javascript; charset=utf-8", headers={"cache-control": "no-cache"}
        )

    @router.get("/", include_in_schema=False)
    async def index() -> Response:
        return send_index()

    @router.api_route(
        "/{path:path}", methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"], include_in_schema=False
    )
    async def anything(path: str, request: Request) -> Response:
        url = "/" + path
        if is_api_path(url):
            # an unknown API path never reaches the API's own middleware: give it the API's headers here
            protocol = request.scope.get("scheme", "http")
            headers = {**API_SECURITY_HEADERS, **hsts_headers(str(protocol), cookie_secure), "vary": "Origin"}
            return JSONResponse(not_found(request.method, url), status_code=404, headers=headers)
        if request.method in ("GET", "HEAD"):
            try:
                target = (base / path).resolve()
                found = _inside(base, target) and target.is_file()
            except ValueError:  # a NUL byte in the path
                return JSONResponse(not_found(request.method, url), status_code=404)
            if found:
                return _file_response(request, target)
            is_page = not url.startswith("/assets/") and not Path(url).suffix
            if is_page:
                return send_index()
        return JSONResponse(not_found(request.method, url), status_code=404)

    return router


def _file_response(request: Request, file: Path) -> Response:
    """The file itself, or its .br / .gz twin when the browser takes it (the image build writes one beside each large
    file); hashed build files never change, everything else is checked each time."""
    hashed = "assets" in file.parts
    headers = {"cache-control": "public, max-age=31536000, immutable" if hashed else "no-cache"}
    media_type = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
    accepted = {e.split(";")[0].strip() for e in request.headers.get("accept-encoding", "").split(",")}
    for encoding, suffix in (("br", ".br"), ("gzip", ".gz")):
        twin = file.with_name(file.name + suffix)
        if encoding in accepted and twin.is_file():
            headers.update({"content-encoding": encoding, "vary": "Accept-Encoding"})
            return FileResponse(twin, media_type=media_type, headers=headers)
    return FileResponse(file, media_type=media_type, headers=headers)
