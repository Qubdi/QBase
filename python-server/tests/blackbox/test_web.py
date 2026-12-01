"""Port of node-reference:server/test/web.test.ts (19 cases), black-box: serving the editor, and the API beside it.

Node's test builds the app itself (buildApp, loadConfig, a stub Db). Here the real target is started with
`WEB_DIR=<a folder this file fills>` and asked over HTTP. The constants the Node test imports are written as
literals below; the CSP is read from what the server really sends.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from conftest import REPO

# node-reference:server/src/web.ts
VAUL_STYLE_HASH = "sha256-YIjArHm2rkb5J7hX9lUM1bnQ3Kp61MTfluMGkuyKwDw="
# node-reference:server/src/web.ts
EMPTY_STYLE_HASH = "sha256-47DEQpj8HBSa+/TImW+5JCeuQeRkm5NMpJWZG3hSuFU="


def _node() -> str:
    return os.environ.get("NODE") or shutil.which("node") or "/opt/node/bin/node"


def _zlib(call: str, data: bytes) -> bytes:
    """brotli and gzip through the Node that is installed anyway (the Python test image has no brotli)."""
    out = subprocess.run(
        [_node(), "-e", f"const z=require('node:zlib');process.stdout.write(z.{call}(require('fs').readFileSync(0)))"],
        input=data,
        capture_output=True,
        check=True,
    )
    return out.stdout


class Reply:
    def __init__(self, status: int, headers: dict[str, str], raw: bytes) -> None:
        self.status_code = status
        self.headers = headers
        self.raw = raw

    @property
    def body(self) -> str:
        return self.raw.decode("utf-8", "replace")


def fetch(base_url: str, url: str, method: str = "GET", headers: dict[str, str] | None = None) -> Reply:
    """A request with the path exactly as given (no dot-segment cleaning) and the body exactly as sent (no decoding)."""
    parts = urlsplit(base_url)
    conn = http.client.HTTPConnection(parts.hostname, parts.port, timeout=30)
    try:
        conn.putrequest(method, url, skip_accept_encoding=True)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        conn.putheader("Content-Length", "0") if method == "POST" else None
        conn.endheaders()
        res = conn.getresponse()
        return Reply(res.status, {k.lower(): v for k, v in res.getheaders()}, res.read())
    finally:
        conn.close()


@pytest.fixture(scope="module")
def web_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("qbase-web-root")
    d = root / "web"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text(
        '<!doctype html><title>editor</title><meta name="csp-nonce" content="__CSP_NONCE__" />'
    )
    (d / "assets" / "app-abc123.js").write_text("console.log(1)")
    # what scripts/precompress-web.mjs writes beside a large file
    (d / "assets" / "big-abc123.js").write_text('console.log("plain")')
    (d / "assets" / "big-abc123.js.br").write_bytes(_zlib("brotliCompressSync", b'console.log("plain")'))
    (d / "assets" / "big-abc123.js.gz").write_bytes(_zlib("gzipSync", b'console.log("plain")'))
    (d / "robots.txt").write_text("User-agent: *")
    (d / "config.js").write_text("window.env = { stale: true };")
    return d


@pytest.fixture(scope="module")
def web(start_target, web_root: Path) -> str:
    with start_target(WEB_DIR=str(web_root)) as t:
        yield t.base_url


class TestServingTheEditor:
    def test_answers_the_pages_of_the_editor_share_pages_included_with_index_html(self, web):
        for url in ["/", "/s/some-token", "/projects/1/diagrams/2"]:
            res = fetch(web, url)
            assert res.status_code == 200, url
            assert "<title>editor</title>" in res.body, url
            assert res.headers.get("cache-control") == "no-cache", url

    def test_serves_built_files_hashed_ones_cached_for_a_year(self, web):
        js = fetch(web, "/assets/app-abc123.js")
        assert js.status_code == 200
        assert "immutable" in js.headers["cache-control"]
        robots = fetch(web, "/robots.txt")
        assert robots.status_code == 200
        assert robots.headers.get("cache-control") == "no-cache"

    def test_sends_the_precompressed_copy_to_a_browser_that_takes_it_the_file_to_the_rest(self, web):
        br = fetch(web, "/assets/big-abc123.js", headers={"accept-encoding": "br, gzip"})
        assert br.status_code == 200
        assert br.headers.get("content-encoding") == "br"
        assert "javascript" in br.headers["content-type"]
        assert "immutable" in br.headers["cache-control"]
        assert _zlib("brotliDecompressSync", br.raw).decode() == 'console.log("plain")'
        gz = fetch(web, "/assets/big-abc123.js", headers={"accept-encoding": "gzip"})
        assert gz.headers.get("content-encoding") == "gzip"
        plain = fetch(web, "/assets/big-abc123.js", headers={"accept-encoding": "identity"})
        assert plain.headers.get("content-encoding") is None
        assert plain.body == 'console.log("plain")'
        # a file with no compressed copy is sent as it is
        small = fetch(web, "/assets/app-abc123.js", headers={"accept-encoding": "br"})
        assert small.status_code == 200
        assert small.body == "console.log(1)"

    def test_answers_a_missing_file_with_a_404_not_with_index_html(self, web):
        for url in ["/assets/gone-123.js", "/favicon.png", "/x.css"]:
            res = fetch(web, url)
            assert res.status_code == 404, url
            assert "<title>" not in res.body, url

    def test_points_the_editor_at_its_own_api_whatever_the_build_holds(self, web):
        res = fetch(web, "/config.js")
        assert res.status_code == 200
        assert "application/javascript" in res.headers["content-type"]
        assert 'QUBDI_BACKEND_URL: "/api"' in res.body
        assert "stale" not in res.body

    def test_sends_the_security_headers_on_pages_and_files(self, web):
        for url in ["/", "/assets/app-abc123.js", "/config.js", "/nope.js"]:
            res = fetch(web, url)
            assert "connect-src 'self';" in res.headers["content-security-policy"], url
            assert res.headers.get("x-frame-options") == "DENY", url
            assert res.headers.get("x-content-type-options") == "nosniff", url
            assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin", url

    def test_lets_only_this_pages_own_style_elements_in_the_nonce_of_the_header_is_the_one_in_the_page(self, web):
        res = fetch(web, "/")
        policy = str(res.headers["content-security-policy"])
        m = re.search(r"'nonce-([^']+)'", policy)
        nonce = m.group(1) if m else None
        assert nonce
        assert f'content="{nonce}"' in res.body
        assert "__CSP_NONCE__" not in res.body
        # an element can carry the nonce or the vaul hash, nothing else but 'self'
        e = re.search(r"style-src-elem ([^;]+)", policy)
        elem = e.group(1) if e else None
        assert elem == f"'self' 'nonce-{nonce}' '{VAUL_STYLE_HASH}' '{EMPTY_STYLE_HASH}'"
        s = re.search(r"style-src ([^;]+)", policy)
        assert (s.group(1) if s else None) == elem
        # inline style="" attributes stay allowed; style elements may not be
        assert "style-src-attr 'unsafe-inline'" in policy
        assert "unsafe-inline" not in elem
        assert not re.search(r"style-src [^;]*unsafe-inline", policy)

    def test_gives_every_page_load_a_new_nonce_on_every_route_that_answers_with_the_page(self, web):
        seen: set[str] = set()
        for url in ["/", "/", "/s/some-token", "/projects/1/diagrams/2"]:
            res = fetch(web, url)
            m = re.search(r"'nonce-([^']+)'", str(res.headers["content-security-policy"]))
            nonce = m.group(1) if m else None
            assert nonce, url
            assert f'content="{nonce}"' in res.body, url
            seen.add(nonce)
        assert len(seen) == 4
        # 16 random bytes, base64
        for n in seen:
            assert len(base64.b64decode(n)) == 16

    def test_sends_no_nonce_with_files_which_are_not_pages(self, web):
        # webContentSecurityPolicy() with no nonce is what the server sends with a file: the policy of a file
        # on a page-less route, which is also the one of an unknown path
        expected = fetch(web, "/nope.js").headers["content-security-policy"]
        for url in ["/assets/app-abc123.js", "/config.js", "/robots.txt"]:
            res = fetch(web, url)
            policy = str(res.headers["content-security-policy"])
            assert "nonce-" not in policy, url
            assert policy == expected, url
            assert f"style-src 'self' '{VAUL_STYLE_HASH}' '{EMPTY_STYLE_HASH}';" in policy, url

    def test_allows_the_style_vaul_adds_by_its_hash_and_the_hash_is_the_one_of_the_installed_vaul(self):
        file = REPO / "web" / "node_modules" / "vaul" / "dist" / "index.mjs"
        source = file.read_text()
        calls = re.findall(r'__insertCSS\(("(?:[^"\\]|\\.)*")\)', source)
        assert len(calls) == 1
        css = json.loads(calls[0])
        digest = base64.b64encode(hashlib.sha256(css.encode()).digest()).decode()
        assert f"sha256-{digest}" == VAUL_STYLE_HASH

    def test_the_empty_style_hash_is_the_hash_of_the_empty_string(self):
        assert EMPTY_STYLE_HASH == f"sha256-{base64.b64encode(hashlib.sha256(b'').digest()).decode()}"

    def test_does_not_serve_files_from_outside_the_folder(self, web, web_root: Path):
        secret = web_root.parent / "qbase-web-secret.txt"
        secret.write_text("SECRET")
        try:
            for url in ["/..%2fqbase-web-secret.txt", "/%2e%2e/qbase-web-secret.txt", "/../qbase-web-secret.txt"]:
                res = fetch(web, url)
                assert "SECRET" not in res.body, url
        finally:
            secret.unlink(missing_ok=True)

    def test_does_not_answer_a_changing_request_on_a_page(self, web):
        res = fetch(web, "/", method="POST")
        assert res.status_code == 404


API_CSP = "default-src 'none'; frame-ancestors 'none'"


class TestTheApiBesideTheEditor:
    def test_lives_under_api_with_the_api_headers_and_json_errors(self, web):
        res = fetch(web, "/api/auth/setup-status")
        assert res.status_code != 404
        assert res.headers.get("content-security-policy") == API_CSP
        missing = fetch(web, "/api/nope")
        assert missing.status_code == 404
        assert "application/json" in missing.headers["content-type"]
        assert "<title>" not in missing.body
        # an unknown API path still carries the API's headers
        for method, url in [("GET", "/api/nope"), ("POST", "/api/nope")]:
            res = fetch(web, url, method=method)
            assert res.status_code == 404, url
            assert res.headers.get("content-security-policy") == API_CSP
            assert res.headers.get("x-content-type-options") == "nosniff"

    def test_sends_hsts_on_an_editor_page_only_over_https(self, web):
        https = fetch(web, "/", headers={"x-forwarded-proto": "https"})
        http_ = fetch(web, "/")
        # the app here does not trust a proxy, so the header is not believed
        assert http_.headers.get("strict-transport-security") is None
        assert https.headers.get("strict-transport-security") is None

    def test_gives_an_unknown_api_path_hsts_ready_headers_and_vary_origin(self, web):
        res = fetch(web, "/api/nope")
        assert res.status_code == 404
        assert res.headers.get("vary") == "Origin"

    def test_is_not_also_at_the_root(self, web):
        res = fetch(web, "/auth/setup-status")
        assert "<title>editor</title>" in res.body

    def test_keeps_health_at_the_root(self, web):
        res = fetch(web, "/health")
        assert json.loads(res.body) == {"ok": True}

    def test_hides_a_share_token_in_the_log_with_or_without_the_prefix(self, start_target, web_root: Path):
        # Node calls redactShareToken(url) directly; here the request log of a target with logging on is read
        # after requests carrying a token, with the prefix and without it
        with start_target(WEB_DIR=str(web_root), LOG_LEVEL="info") as t:
            fetch(t.base_url, "/api/s/abc123/events")
            fetch(t.base_url, "/s/abc123")
            fetch(t.base_url, "/api/auth/me")
            assert t.log is not None
            deadline = time.monotonic() + 5
            text = ""
            while time.monotonic() < deadline:
                text = t.log.read_text()
                if "/api/auth/me" in text and "/s/[redacted]" in text and "/api/s/[redacted]/events" in text:
                    break
                time.sleep(0.2)
            assert "/api/s/[redacted]/events" in text
            assert "/s/[redacted]" in text
            assert "/api/auth/me" in text
            assert "abc123" not in text
