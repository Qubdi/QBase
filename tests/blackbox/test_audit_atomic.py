"""Port of node-reference:server/test/audit-atomic.test.ts (3 cases): a change and its audit row are one transaction. Black-box.

"Makes every audit insert fail" is done as in Node: the audit_log table is renamed for the length of one request.
"""

from __future__ import annotations

import contextlib

import psycopg
import pytest

from helpers import Session, TestUser


@pytest.fixture(scope="module")
def world(module_session: Session, database_url: str):
    s = module_session
    admin = s.register_user("admin@example.com")
    other = s.register_user("other@example.com")
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": s, "admin": admin, "other": other, "conn": conn}


@contextlib.contextmanager
def broken_audit(conn):
    conn.execute("ALTER TABLE audit_log RENAME TO audit_log_away")
    try:
        yield
    finally:
        conn.execute("ALTER TABLE audit_log_away RENAME TO audit_log")


def count(conn, sql: str, params: tuple) -> int:
    return conn.execute(sql, params).fetchone()[0]


class TestAChangeAndItsAuditRowAreOneTransaction:
    def test_does_not_delete_a_diagram_whose_log_row_could_not_be_written(self, world):
        s, admin, conn = world["s"], world["admin"], world["conn"]
        diagram_id = s.create_diagram(admin, "Keep me")
        with broken_audit(conn):
            res = s.client.delete(f"/diagrams/{diagram_id}", headers=admin.headers)
        assert res.status_code == 500
        assert count(conn, "select count(*) from diagrams where id = %s", (diagram_id,)) == 1

    def test_does_not_delete_an_account_whose_log_row_could_not_be_written(self, world):
        s, admin, other, conn = world["s"], world["admin"], world["other"], world["conn"]
        with broken_audit(conn):
            res = s.client.delete(f"/admin/users/{other.id}", headers=admin.headers)
        assert res.status_code == 500
        assert count(conn, "select count(*) from users where id = %s", (other.id,)) == 1

    def test_does_not_change_accounts_in_bulk_when_the_log_rows_could_not_be_written(self, world):
        s, admin, other, conn = world["s"], world["admin"], world["other"], world["conn"]
        with broken_audit(conn):
            res = s.client.post(
                "/admin/users/bulk", headers=admin.headers, json={"action": "disable", "ids": [other.id]}
            )
        assert res.status_code == 500
        assert conn.execute("select is_active from users where id = %s", (other.id,)).fetchone()[0] is True
