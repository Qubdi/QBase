"""Port of node-reference:server/test/introspect-byte-budget.test.ts (5 cases). White-box: qbase_server.introspect.byte_budget and
.postgres (not built yet). The fake servers are real asyncio TCP servers on 127.0.0.1, as in Node.

Contract chosen:
  - `MAX_RESPONSE_BYTES == 64 * 1024 * 1024`; `ResponseTooLargeError` (message "more than N MB of metadata").
  - `limit_received_bytes(reader, writer, limit=MAX_RESPONSE_BYTES)` wraps an asyncio.StreamReader: the returned reader's
    `await read(n)` passes bytes through up to `limit` in total; once the total passes it, the writer is closed and
    ResponseTooLargeError is raised from the read.
  - `await connect_postgres(params, address, max_response_bytes=MAX_RESPONSE_BYTES)` with params a dict (dialect, host, port,
    database, user, password, ssl, trust_server_certificate) and address {"address", "family"}; returns an introspector with
    `await close()`, and raises ResponseTooLargeError when the server sends more than the budget.
"""

from __future__ import annotations

import asyncio
import re
import struct

import pytest

from helpers import impl

AUTH_OK = bytes([0x52, 0, 0, 0, 8, 0, 0, 0, 0])
READY_FOR_QUERY = bytes([0x5A, 0, 0, 0, 5, 0x49])


def parameter_status(name: str, value: str) -> bytes:
    body = f"{name}\0{value}\0".encode()
    return b"S" + struct.pack(">i", len(body) + 4) + body


PARAMS = {
    "dialect": "postgresql",
    "host": "127.0.0.1",
    "port": 0,
    "database": "x",
    "user": "u",
    "password": "p",
    "ssl": False,
    "trust_server_certificate": False,
}


def budget():
    return impl("qbase_server.introspect.byte_budget")


async def listen(on_connection):
    server = await asyncio.start_server(on_connection, "127.0.0.1", 0)
    return server, server.sockets[0].getsockname()[1]


class TestLimitReceivedBytes:
    def test_lets_everything_through_up_to_the_limit_and_cuts_the_socket_after_it(self):
        mod = budget()

        async def go():
            async def on_conn(reader, writer):
                writer.write(bytes(100))
                await writer.drain()
                await asyncio.sleep(0.03)
                writer.write(bytes(100))
                await writer.drain()

            server, port = await listen(on_conn)
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            limited = mod.limit_received_bytes(reader, writer, 150)
            got = 0
            try:
                with pytest.raises(mod.ResponseTooLargeError) as info:
                    while True:
                        chunk = await limited.read(65536)
                        if not chunk:
                            break
                        got += len(chunk)
                assert re.search(r"more than .* MB of metadata", str(info.value))
                assert got >= 100
                assert writer.is_closing()
            finally:
                writer.close()
                server.close()

        asyncio.run(go())

    def test_does_not_cut_a_connection_that_stays_within_the_limit(self):
        mod = budget()

        async def go():
            async def on_conn(reader, writer):
                writer.write(bytes(1000))
                await writer.drain()
                writer.close()

            server, port = await listen(on_conn)
            reader, writer = await asyncio.open_connection("127.0.0.1", port)
            limited = mod.limit_received_bytes(reader, writer, 5000)
            total = 0
            while True:
                chunk = await limited.read(65536)
                if not chunk:
                    break
                total += len(chunk)
            writer.close()
            server.close()
            return total

        assert asyncio.run(go()) == 1000

    def test_defaults_to_a_limit_far_above_any_real_catalog(self):
        assert budget().MAX_RESPONSE_BYTES == 64 * 1024 * 1024


class TestConnectPostgresResponseBudget:
    def test_still_connects_when_the_server_answers_normally_the_counter_takes_nothing_from_the_driver(self):
        pg = impl("qbase_server.introspect.postgres")

        async def go():
            async def on_conn(reader, writer):
                await reader.read(65536)
                writer.write(AUTH_OK + parameter_status("server_version", "16.0") + READY_FOR_QUERY)
                await writer.drain()
                await asyncio.sleep(1)

            server, port = await listen(on_conn)
            try:
                intro = await pg.connect_postgres({**PARAMS, "port": port}, {"address": "127.0.0.1", "family": 4})
                await intro.close()
            finally:
                server.close()

        asyncio.run(go())

    def test_closes_the_connection_of_a_server_that_never_stops_sending(self):
        mod, pg = budget(), impl("qbase_server.introspect.postgres")

        async def go():
            async def on_conn(reader, writer):
                await reader.read(65536)
                writer.write(AUTH_OK)
                try:
                    while not writer.is_closing():
                        writer.write(parameter_status("x", "y" * 2000))
                        await writer.drain()
                        await asyncio.sleep(0.001)
                except ConnectionError:
                    pass

            server, port = await listen(on_conn)
            try:
                with pytest.raises(mod.ResponseTooLargeError, match=r"more than .* MB of metadata"):
                    await pg.connect_postgres(
                        {**PARAMS, "port": port}, {"address": "127.0.0.1", "family": 4}, max_response_bytes=50_000
                    )
            finally:
                server.close()

        asyncio.run(go())
