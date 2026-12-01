"""Black-box half of node-reference:server/test/audit-best-effort.test.ts (1 of 3 cases; the other 2 are in
tests/unit/test_audit_best_effort.py).

"is logged with the request id and does not fail a plain-db action": Node spied on console.error; here the server's
own output file is read. The line is part of the server's contract: "Audit row lost (diagram.create)" and "[request ".
"""

from __future__ import annotations

import psycopg

from helpers import Session


def test_is_logged_with_the_request_id_and_does_not_fail_a_plain_db_action(module_session: Session, target, database_url):
    if target.log is None:
        import pytest

        pytest.skip("the server's output is not available (QBASE_URL)")
    s = module_session
    admin = s.register_user("admin@example.com")
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("ALTER TABLE audit_log RENAME TO audit_log_away")
        try:
            # create_diagram audits with the plain db after the row is stored
            diagram_id = s.create_diagram(admin, "Made while the log was broken")
        finally:
            conn.execute("ALTER TABLE audit_log_away RENAME TO audit_log")
        assert diagram_id
        out = target.log.read_text()
        assert any("Audit row lost (diagram.create)" in line and "[request " in line for line in out.splitlines())
        assert conn.execute("select count(*) from diagrams where id = %s", (diagram_id,)).fetchone()[0] == 1
