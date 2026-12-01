"""Port of node-reference:server/src/introspect/byte-budget.ts.

The most one introspection connection may receive, in bytes. A real catalog is a few megabytes at the very most; a hostile
database server can send without end, and the driver keeps everything it reads in memory.
"""

from __future__ import annotations

import asyncio
from typing import Any

MAX_RESPONSE_BYTES = 64 * 1024 * 1024


class ResponseTooLargeError(Exception):
    def __init__(self, limit: int) -> None:
        super().__init__(
            f"The database sent more than {round(limit / (1024 * 1024))} MB of metadata; the connection was closed."
        )


class LimitedReader:
    """Counts what a stream receives; once the total passes `limit` the writer is closed and ResponseTooLargeError is raised
    from the read. The count is of raw bytes on the wire, so it holds however the data is framed."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter, limit: int) -> None:
        self._reader = reader
        self._writer = writer
        self._limit = limit
        self.received = 0

    def _count(self, chunk: bytes) -> bytes:
        self.received += len(chunk)
        if self.received > self._limit:
            self._writer.close()
            raise ResponseTooLargeError(self._limit)
        return chunk

    async def read(self, n: int = -1) -> bytes:
        return self._count(await self._reader.read(n))

    async def readexactly(self, n: int) -> bytes:
        return self._count(await self._reader.readexactly(n))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._reader, name)


def limit_received_bytes(
    reader: asyncio.StreamReader, writer: asyncio.StreamWriter, limit: int = MAX_RESPONSE_BYTES
) -> LimitedReader:
    return LimitedReader(reader, writer, limit)
