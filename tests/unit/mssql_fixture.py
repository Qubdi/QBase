"""Helper for the SQL Server tests (not a test module): port of mssqlRequired and MSSQL_SKIP_NOTICE from
node-reference:server/test/introspect-mssql-fixture.ts. It decides whether a missing SQL Server may skip the SQL Server tests (a developer
machine) or must fail them (a CI job that set the container up).
"""

from __future__ import annotations

from collections.abc import Mapping

MSSQL_SKIP_NOTICE = (
    "SQL Server introspection tests SKIPPED: no reachable SQL Server. Start deploy/docker-compose.mssql.yml and set "
    "MSSQL_SA_PASSWORD, or set REQUIRE_MSSQL=1 to make this a failure."
)


def mssql_required(env: Mapping[str, str]) -> bool:
    if env.get("REQUIRE_MSSQL") == "1":
        return True
    return bool(env.get("CI")) and bool(env.get("MSSQL_SA_PASSWORD"))
