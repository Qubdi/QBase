"""Helpers shared by the black-box introspection tests (not a test module).

A real PostgreSQL database stands where Node gave the app a PostgresIntrospector: the test cluster hosts a database made
from DDL, a read-only login (`introspect_reader`) is created for the server to use (the server refuses a privileged
login), and a recording TCP proxy sits in front of it so the statements the server really sends can be read from the
wire (Node wrapped client.query for that).
"""

from __future__ import annotations

import socket
import struct
import threading
from urllib.parse import urlsplit, urlunsplit

import psycopg

from faults import FaultProxy

READER = "introspect_reader"
PASSWORD = "intro-p@ss-SECRET"
ENV = {
    "CONNECTION_KEY": "a-long-enough-connection-key-for-the-real-config",
    "SECRETS_KEY": "a-long-enough-connection-key-for-the-real-config",
    "INTROSPECT_ALLOW_HOSTS": "127.0.0.1",
}


def with_db(url: str, database: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, "/" + database, "", ""))


class RecordingProxy(FaultProxy):
    """FaultProxy that keeps the bytes each client connection sent, to read the statements back."""

    def __init__(self, host: str, port: int) -> None:
        self.streams: list[bytearray] = []
        super().__init__(host, port)

    def reset(self) -> None:
        self.streams = []

    def _pipe(self, client: socket.socket) -> None:  # type: ignore[override]
        try:
            upstream = socket.create_connection(self._upstream, timeout=5)
        except OSError:
            self._close(client)
            return
        upstream.settimeout(None)
        with self._lock:
            self._open.append(upstream)
        record = bytearray()
        self.streams.append(record)

        def pump(src: socket.socket, dst: socket.socket, keep: bytearray | None) -> None:
            try:
                while data := src.recv(65536):
                    if keep is not None:
                        keep.extend(data)
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                self._close(src)
                self._close(dst)

        threading.Thread(target=pump, args=(upstream, client, None), daemon=True).start()
        pump(client, upstream, record)


def statements(stream: bytes) -> list[str]:
    """The SQL text a PostgreSQL client sent: simple queries ('Q') and the text of Parse ('P') messages."""
    out: list[str] = []
    (length,) = struct.unpack(">i", stream[:4])
    i = length  # the startup message has no type byte
    while i + 5 <= len(stream):
        kind = chr(stream[i])
        (n,) = struct.unpack(">i", stream[i + 1 : i + 5])
        body = bytes(stream[i + 5 : i + 1 + n])
        if kind == "Q":
            out.append(body.rstrip(b"\0").decode())
        elif kind == "P":
            _name, rest = body.split(b"\0", 1)
            out.append(rest.split(b"\0", 1)[0].decode())
        i += 1 + n
    return out


def create_database(admin_url: str, name: str, ddl: str, schemas: list[str]) -> None:
    with psycopg.connect(admin_url, autocommit=True) as a:
        if not a.execute("select 1 from pg_roles where rolname = %s", (READER,)).fetchone():
            a.execute(f"create role {READER} login password '{PASSWORD}'")
        a.execute(f"alter role {READER} password '{PASSWORD}'")
        a.execute(f"drop database if exists {name} with (force)")
        a.execute(f"create database {name}")
    with psycopg.connect(with_db(admin_url, name), autocommit=True) as c:
        c.execute(ddl)
        names = ", ".join(schemas)
        c.execute(f"grant usage on schema {names} to {READER}")
        c.execute(f"grant select on all tables in schema {names} to {READER}")


def drop_database(admin_url: str, name: str) -> None:
    with psycopg.connect(admin_url, autocommit=True) as a:
        a.execute(f"drop database if exists {name} with (force)")


def connection(proxy: RecordingProxy, database: str, password: str = PASSWORD) -> dict:
    return {
        "dialect": "postgresql",
        "host": "127.0.0.1",
        "port": proxy.port,
        "database": database,
        "user": READER,
        "password": password,
        "ssl": False,
    }
