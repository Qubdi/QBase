"""Lets code that has no request in hand (the audit helper) name it in a log line."""

from __future__ import annotations

from contextvars import ContextVar

request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
