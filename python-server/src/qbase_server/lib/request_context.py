"""Lets code that has no request in hand (the audit helper) name it in a log line."""

from __future__ import annotations

from contextvars import ContextVar

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)

# the address of the client of the request being served, for what is sent on its behalf (QAuth throttles by it)
client_ip: ContextVar[str | None] = ContextVar("client_ip", default=None)
