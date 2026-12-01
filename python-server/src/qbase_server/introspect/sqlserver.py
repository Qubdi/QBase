"""SQL Server introspection. Not ported yet: the driver is still an open decision (docs/rewrite-decisions.md). Only what the
routes need to answer is here: the error a privileged login raises, and a connector that says it is unavailable."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any


class PrivilegedLoginError(Exception):
    """The SQL Server login can do more than read; the operator has not allowed that."""

    def __init__(self) -> None:
        super().__init__("privileged login")


async def connect_sqlserver(
    params: Mapping[str, Any], target: Mapping[str, Any], allow_privileged: bool = False
) -> Any:
    raise NotImplementedError("SQL Server introspection is not available in the Python server yet")
