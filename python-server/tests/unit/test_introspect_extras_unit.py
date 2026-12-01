"""White-box half of node-reference:server/test/introspect-extras.test.ts (1 of 14 cases; the other 13 are black-box in
tests/blackbox/test_introspect_extras.py). Module not built yet.

Contract: qbase_server.introspect.postgres.POSTGRES_QUERIES (dict name -> sql) and
qbase_server.introspect.readonly_guard.assert_read_only_sql(sql), which raises on anything that is not read-only.
"""

from __future__ import annotations

from helpers import impl


def test_sends_only_read_only_statements():
    queries = impl("qbase_server.introspect.postgres").POSTGRES_QUERIES
    assert_read_only = impl("qbase_server.introspect.readonly_guard").assert_read_only_sql
    for sql in queries.values():
        assert_read_only(sql)
