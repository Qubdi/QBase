"""Port of node-reference:server/test/introspect-sqlserver-redirect.test.ts (2 cases). White-box:
qbase.introspect.sqlserver.connect_sql_server (module not built yet).

A SQL Server may answer a login with "connect to this host and port instead" (Azure does, for its gateways). The
client may follow it on its own, so a hostile server could aim it at an internal address the net guard never saw.
A fake server (the TDS packets of the Node test, byte for byte) answers the login that way.

Contract chosen: `await connect_sql_server(params: dict, target: dict)` where params has dialect, host, port, database,
user, password, ssl, trustServerCertificate and target is {"address": ..., "family": 4}, the vetted address; it raises
an exception whose message contains "which is not allowed" when the server sends a routing redirect, and never opens a
second connection (to another port, or to another host).
"""

from __future__ import annotations

import asyncio
import re
import socket
import struct
import threading
import time

import pytest

from helpers import impl


def u16(n: int) -> bytes:
    return struct.pack("<H", n)


def packet(payload: bytes) -> bytes:
    head = bytearray(8)
    head[0] = 4  # tabular result
    head[1] = 1  # last packet of the message
    head[2:4] = struct.pack(">H", 8 + len(payload))
    head[6] = 1
    return bytes(head) + payload


# version and "encryption not supported"
def prelogin_reply() -> bytes:
    return bytes([0, 0, 11, 0, 6, 1, 0, 17, 0, 1, 0xFF, 0x10, 0, 0, 0, 0, 0, 2])


# "logged in": interface T-SQL, TDS 7.4, a program name and a version
def login_ack() -> bytes:
    version = struct.pack(">I", 0x74000004)
    body = bytes([1]) + version + bytes([1]) + "x".encode("utf-16-le") + bytes([16, 0, 0, 0])
    return bytes([0xAD]) + u16(len(body)) + body


def redirect_reply(host: str, port: int) -> bytes:
    route = bytes([0]) + u16(port) + u16(len(host)) + host.encode("utf-16-le")
    change = bytes([20]) + u16(len(route)) + route + u16(0)
    env_change = bytes([0xE3]) + u16(len(change)) + change
    done = bytes([0xFD]) + u16(0) + u16(0) + bytes(8)
    return login_ack() + env_change + done


class FakeServer:
    """Listens on every address and notes the local address each client came to."""

    def __init__(self, on_data=None) -> None:
        self.reached: list[str] = []
        self._on_data = on_data
        self._sock = socket.socket()
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(16)
        self.port = self._sock.getsockname()[1]
        self._stop = False
        self._conns: list[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while not self._stop:
            try:
                s, _ = self._sock.accept()
            except OSError:
                return
            self._conns.append(s)
            self.reached.append(s.getsockname()[0])
            threading.Thread(target=self._serve, args=(s,), daemon=True).start()

    def _serve(self, s: socket.socket) -> None:
        try:
            while data := s.recv(65536):
                if self._on_data:
                    self._on_data(s, data)
        except OSError:
            pass

    def close(self) -> None:
        self._stop = True
        self._sock.close()
        for s in self._conns:
            try:
                s.close()
            except OSError:
                pass


@pytest.fixture
def servers():
    made: list[FakeServer] = []
    yield made
    for s in made:
        s.close()


def params(port: int) -> dict:
    return {
        "dialect": "sqlserver",
        "host": "127.0.0.1",
        "port": port,
        "database": "master",
        "user": "sa",
        "password": "x",
        "ssl": False,
        "trustServerCertificate": True,
    }


TARGET = {"address": "127.0.0.1", "family": 4}


def gateway(servers: list[FakeServer], redirect) -> FakeServer:
    def on_data(sock: socket.socket, data: bytes) -> None:
        if data[0] == 0x12:
            sock.sendall(packet(prelogin_reply()))
        elif data[0] == 0x10:
            host, port = redirect()
            sock.sendall(packet(redirect_reply(host, port)))

    server = FakeServer(on_data)
    servers.append(server)
    return server


def refused(port: int) -> Exception | None:
    # imported before the call: a missing module must not pass as "the connect was refused"
    connect = impl("qbase.introspect.sqlserver").connect_sql_server
    try:
        asyncio.run(connect(params(port), TARGET))
    except Exception as e:
        return e
    return None


def after_sentinel(server: FakeServer) -> list[str]:
    """What `server` was reached by, once a connection of our own has been seen too. Connections are accepted in the order
    they were made, so a dial the driver made before this call would be listed before the sentinel: waiting for the
    sentinel (a positive marker) replaces a sleep that a slow run could outgrow."""
    before = len(server.reached)
    with socket.create_connection(("127.0.0.1", server.port), timeout=5):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and len(server.reached) <= before:
            time.sleep(0.01)
    assert len(server.reached) > before, "the fake server never accepted the sentinel connection"
    return server.reached[:-1]  # without the sentinel itself


class TestASqlServerThatRedirectsTheLogin:
    def test_is_not_followed_to_another_port(self, servers):
        internal = FakeServer()
        servers.append(internal)
        server = gateway(servers, lambda: ("127.0.0.1", internal.port))
        err = refused(server.port)
        assert err is not None and re.search(r"which is not allowed", str(err))
        assert after_sentinel(internal) == []
        assert after_sentinel(server) == ["127.0.0.1"]

    def test_is_not_followed_to_another_host(self, servers):
        port = [0]
        server = gateway(servers, lambda: ("127.0.0.2", port[0]))
        port[0] = server.port
        err = refused(server.port)
        assert err is not None and re.search(r"which is not allowed", str(err))
        # only ever the vetted 127.0.0.1, never a second connection to 127.0.0.2
        assert after_sentinel(server) == ["127.0.0.1"]
