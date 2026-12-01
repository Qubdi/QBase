"""White-box half of node-reference:server/test/introspect-failure-modes.test.ts (2 of 13 cases; the other 11 are black-box in
tests/blackbox/test_introspect_failure_modes.py). Modules not built yet.

Both cases need an error that no real PostgreSQL produces: a SQL Server login that is privileged, and the read-only
guard refusing a statement. Contract chosen for the Python server:

  qbase_server.introspect.sqlserver.PrivilegedLoginError           (no arguments)
  qbase_server.introspect.readonly_guard.UnsafeSqlError(message)
  qbase_server.introspect.routes.error_response(exc) -> (status: int, body: dict)
      the mapping of an error from the driver or the guard to what the caller is told

WEAKER (needs owner approval): Node's guard case also checked, through the scripted driver, that the connection that
was opened is still closed (opened == 1, closed == 1). A mapping function has no connection; that part is not asserted
here and must be covered when the route is built (the close happens in a `finally`).
"""

from __future__ import annotations

import json

from helpers import impl


def routes():
    return impl("qbase_server.introspect.routes")


def test_tells_the_caller_a_privileged_sql_server_login_was_refused():
    err = impl("qbase_server.introspect.sqlserver").PrivilegedLoginError()
    status, body = routes().error_response(err)
    assert status == 400
    assert body == {"error": "privileged_login"}


def test_answers_a_read_only_guard_refusal_as_an_internal_error_without_the_sql():
    err = impl("qbase_server.introspect.readonly_guard").UnsafeSqlError('statement "DROP TABLE users" is a write')
    status, body = routes().error_response(err)
    assert status == 500
    assert body == {"error": "internal_error"}
    assert "DROP" not in json.dumps(body)
