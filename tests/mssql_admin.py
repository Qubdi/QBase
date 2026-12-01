"""Test setup only: a plain pyodbc connection to a SQL Server (no relay, no allowlist) to create and drop the sample
database the introspection tests read. Not part of the server."""

from __future__ import annotations

import asyncio
from typing import Any

import pyodbc

pyodbc.pooling = False


class AdminConnection:
    def __init__(self, conn: pyodbc.Connection) -> None:
        self._conn = conn

    async def batch(self, text: str) -> list[dict[str, Any]]:
        def run() -> list[dict[str, Any]]:
            cur = self._conn.cursor()
            try:
                cur.execute(text)
                if cur.description is None:
                    return []
                names = [d[0] for d in cur.description]
                return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]
            finally:
                cur.close()

        return await asyncio.to_thread(run)

    async def close(self) -> None:
        await asyncio.to_thread(self._conn.close)


async def open_admin(params: dict[str, Any]) -> AdminConnection:
    text = (
        "Driver={ODBC Driver 18 for SQL Server};"
        f"Server=tcp:{'127.0.0.1' if params['host'] == 'localhost' else params['host']},{params['port']};Database={{{params['database']}}};"
        f"UID={{{params['user']}}};PWD={{{params['password']}}};Encrypt=no;TrustServerCertificate=yes"
    )
    conn = await asyncio.to_thread(lambda: pyodbc.connect(text, autocommit=True, timeout=10))
    return AdminConnection(conn)
