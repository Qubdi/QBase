"""Port of node-reference:server/test/postgres-ssl.test.ts (4 cases). White-box: qbase_server.introspect.postgres (not built yet).

Contract chosen: `postgres_ssl(ssl, trust_server_certificate, host)` returns False when TLS is off, otherwise a dict
{"verify": bool} plus {"server_name": host} when the host is a name (an IP literal gets no server name, so no SNI).
"""

from __future__ import annotations

from helpers import impl


def ssl_of(**kw):
    return impl("qbase_server.introspect.postgres").postgres_ssl(**kw)


BASE = {"ssl": True, "trust_server_certificate": False}


class TestPostgresSsl:
    def test_is_off_when_tls_is_off(self):
        assert ssl_of(**{**BASE, "ssl": False}, host="db.example.com") is False

    def test_sends_the_hostname_for_sni(self):
        assert ssl_of(**BASE, host="db.example.com") == {"server_name": "db.example.com", "verify": True}

    def test_sends_no_servername_for_an_ip_literal(self):
        for host in ["10.0.0.5", "203.0.113.9", "2606:4700::1111"]:
            ssl = ssl_of(**BASE, host=host)
            assert ssl == {"verify": True}
            assert "server_name" not in ssl

    def test_honours_trust_server_certificate(self):
        ssl = ssl_of(ssl=True, trust_server_certificate=True, host="h.example")
        assert ssl["verify"] is False
