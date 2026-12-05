"""Port of node-reference:server/test/webhook-deadline.test.ts (6 cases). White-box: qbase.drift.webhook (module not built yet).

Contract chosen for the Python module:
  async post_json(url, body, *, allow=(), deadline_ms=None, on_failure=None) -> dict
      {"ok": True, "status": 200} on delivery; {"ok": False, "error": text} otherwise. `on_failure(reason)` gets the real
      reason (for the log); `error` is one of a fixed few texts: "timed out", WEBHOOK_HOST_REFUSED, WEBHOOK_CONNECTION_FAILED,
      or a text naming https for a plain-http URL whose host the allow list does not name.
  parse_webhook_url(url, allow=None) -> dict with "url" or "error"
  WEBHOOK_HOST_REFUSED = "host not allowed", WEBHOOK_CONNECTION_FAILED = "connection failed" (literals of drift/webhook.ts)
Local servers (a plain HTTP server, and a raw socket that trickles headers) stand in for Node's http.createServer.
"""

from __future__ import annotations

import asyncio
import contextlib
import http.server
import json
import re
import socket
import threading
import time

from helpers import impl


def closed_port() -> int:
    """A port that was free a moment ago and has nothing listening on it."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def webhook():
    return impl("qbase.drift.webhook")


@contextlib.contextmanager
def plain_server():
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers.get("content-length") or 0))
            self.send_response(200)
            self.send_header("content-length", "2")
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def redirecting_server(location: str):
    """Answers every POST with a 302 to `location`; `hits` lists what reached it."""
    hits: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(self.path)
            self.rfile.read(int(self.headers.get("content-length") or 0))
            self.send_response(302)
            self.send_header("location", location)
            self.send_header("content-length", "0")
            self.end_headers()

        def log_message(self, *_a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield server.server_address[1], hits
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def trickle_server():
    """Answers with headers that never end, one small piece every 40 ms: an idle timeout keeps being reset."""
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen()
    stop = threading.Event()
    conns: list[socket.socket] = []

    def serve():
        listener.settimeout(0.2)
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except (TimeoutError, OSError):
                continue
            conns.append(conn)

            def drip(c=conn):
                try:
                    c.recv(65536)
                    c.sendall(b"HTTP/1.1 200 OK\r\n")
                    while not stop.is_set():
                        c.sendall(b"X-Slow: yes\r\n")
                        time.sleep(0.04)
                except OSError:
                    pass

            threading.Thread(target=drip, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    try:
        yield listener.getsockname()[1]
    finally:
        stop.set()
        for c in conns:
            with contextlib.suppress(OSError):
                c.close()
        listener.close()


class TestPostJsonDeadline:
    def test_delivers_to_a_normal_server(self):
        w = webhook()
        with plain_server() as port:
            r = asyncio.run(w.post_json(f"http://127.0.0.1:{port}/h", {"a": 1}, allow=["127.0.0.1"]))
        assert r == {"ok": True, "status": 200}

    def test_gives_up_on_a_server_that_trickles_its_reply_instead_of_holding_the_check_open(self):
        w = webhook()
        with trickle_server() as port:
            started = time.monotonic()
            r = asyncio.run(w.post_json(f"http://127.0.0.1:{port}/h", {"a": 1}, allow=["127.0.0.1"], deadline_ms=300))
            elapsed = time.monotonic() - started
        assert r == {"ok": False, "error": "timed out"}
        assert elapsed < 2


class TestWebhookUrlScheme:
    def test_takes_https_and_plain_http_only_for_an_allow_listed_host(self):
        parse = webhook().parse_webhook_url
        assert "url" in parse("https://hooks.example.com/x")
        assert "error" in parse("http://hooks.example.com/x")
        assert "error" in parse("http://hooks.example.com/x", ["other.example.com"])
        assert "url" in parse("http://hooks.example.com/x", ["hooks.example.com"])
        assert "url" in parse("http://10.1.2.3/x", ["10.0.0.0/8"])
        assert "url" in parse("http://[::1]:8080/x", ["::1"])
        assert "error" in parse("ftp://hooks.example.com/x", ["hooks.example.com"])

    def test_refuses_to_send_over_http_to_a_host_the_list_does_not_name(self):
        r = asyncio.run(webhook().post_json(f"http://127.0.0.1:{closed_port()}/h", {}, allow=[]))
        assert r["ok"] is False
        assert re.search(r"https", r["error"])


class TestPostJsonRefusesPrivateTargets:
    def test_refuses_the_cloud_metadata_address_and_ipv6_loopback(self):
        w = webhook()
        for url in ["https://169.254.169.254/latest/meta-data", "https://[::1]/h", "https://127.0.0.1/h"]:
            r = asyncio.run(w.post_json(url, {}, allow=[]))
            assert r == {"ok": False, "error": w.WEBHOOK_HOST_REFUSED}, url

    def test_does_not_follow_a_redirect_to_another_host(self):
        with redirecting_server("http://127.0.0.1:1/never") as (port, hits):
            r = asyncio.run(
                webhook().post_json(f"http://127.0.0.1:{port}/h", {"a": 1}, allow=["127.0.0.1"])
            )
        assert hits == ["/h"]
        assert r == {"ok": False, "status": 302}


class TestPostJsonFailuresAnswerWithAFixedText:
    def test_does_not_say_which_address_class_a_refused_host_belongs_to(self):
        w = webhook()
        reasons: list[str] = []
        r = asyncio.run(w.post_json("https://10.1.2.3/h", {}, allow=[], on_failure=reasons.append))
        assert r == {"ok": False, "error": w.WEBHOOK_HOST_REFUSED}
        # the log gets the real reason
        assert len(reasons) == 1
        assert reasons[0] != ""
        assert not re.search(r"10\.1\.2\.3|private|loopback", json.dumps(r), re.I)

    def test_does_not_pass_on_the_driver_text_of_a_refused_connection(self):
        w = webhook()
        reasons: list[str] = []
        port = closed_port()
        r = asyncio.run(w.post_json(f"http://127.0.0.1:{port}/h", {}, allow=["127.0.0.1"], on_failure=reasons.append))
        assert r == {"ok": False, "error": w.WEBHOOK_CONNECTION_FAILED}
        assert re.search(r"ECONNREFUSED|refused", " ".join(reasons), re.I)
