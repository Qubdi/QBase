"""Port of node-reference:server/src/introspect/types.ts: what every database engine's introspector shares."""

from __future__ import annotations

import base64
from collections.abc import Awaitable, Callable, Mapping
from typing import Any, Literal, Protocol, TypedDict

Dialect = Literal["postgresql", "sqlserver"]

# a dict of the shape the metadata importer reads (the frontend's DatabaseMetadata)
DatabaseMetadata = dict[str, Any]


class ConnectionParams(TypedDict):
    dialect: Dialect
    host: str
    port: int
    database: str
    user: str
    password: str
    ssl: bool  # encrypt the connection
    trust_server_certificate: bool  # accept self-signed / unverifiable server certificates


class CatalogSchema(TypedDict):
    schema: str
    tables: list[str]
    views: list[str]


class Introspector(Protocol):
    async def catalog(self) -> list[CatalogSchema]: ...
    async def introspect(self, schemas: list[str]) -> DatabaseMetadata: ...
    async def close(self) -> None: ...


IntrospectorFactory = Callable[[Mapping[str, Any], Mapping[str, Any]], Awaitable[Introspector]]

DEFAULT_PORTS: dict[str, int] = {"postgresql": 5432, "sqlserver": 1433}

STATEMENT_TIMEOUT_MS = 20_000


def encode_view_definition(text: str, encoding: Literal["utf8", "utf16le"]) -> str:
    """The importer expects view definitions base64-encoded: UTF-8 for most engines, UTF-16LE for SQL Server."""
    codec = "utf-16-le" if encoding == "utf16le" else "utf-8"
    return base64.b64encode(text.encode(codec, "surrogatepass")).decode("ascii")
