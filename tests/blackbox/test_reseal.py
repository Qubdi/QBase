"""Black-box half of node-reference:server/test/reseal.test.ts (2 of 4 cases; the other 2 are in tests/unit/test_reseal_unit.py).

resealStoredSecrets runs when the server starts (runStartupTasks, before it listens), so each case seeds the rows with
SQL, starts a second server process on the same database (start_target.extra: the harness waits until it answers, which
is after the re-seal) and reads the rows back; the counts Node returned are read from the start-up log lines
"Re-sealed N value(s) in <column>" and "Warning: N value(s) in <column> could not be opened ...".
Values are written and opened by crypto_box_node.py (the formats of crypto-box.ts).

Differences from Node: the two-factor secrets are no longer re-sealed (local two-factor is gone); the QAuth refresh token of a
session (sessions.idp_refresh_enc) is, bound to the session id.
"""

from __future__ import annotations

import re

import crypto_box_node as box
import psycopg
import pytest

from helpers import Session

CONNECTION_KEY = "a-connection-key-of-32-characters!"
SECRETS_KEY = "a-secrets-key-of-32-characters-yes"
KEYS = {"CONNECTION_KEY": CONNECTION_KEY, "SECRETS_KEY": SECRETS_KEY}

pytestmark = pytest.mark.config(**KEYS)


@pytest.fixture(scope="module")
def world(module_session: Session, database_url: str):
    s = module_session
    owner = s.register_user("owner@example.com")
    project_id = s.project_for()
    diagram_id = s.create_diagram(owner)
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": s, "owner": owner, "project": project_id, "diagram": diagram_id, "conn": conn}


def share_link(w) -> dict:
    res = w["s"].client.post(f"/diagrams/{w['diagram']}/share-links", headers=w["owner"].headers, json={})
    return res.json()


def start_again(start_target, read) -> None:
    """Starts another server on the same database (its start-up runs the re-seal), then calls read(log_text)."""
    with start_target.extra(**KEYS) as t:
        read(t.log.read_text() if t.log else "")


def resealed(log: str) -> dict[str, int]:
    return {m[2]: int(m[1]) for m in re.finditer(r"Re-sealed (\d+) value\(s\) in (\S+)", log)}


def unreadable(log: str) -> dict[str, int]:
    return {m[2]: int(m[1]) for m in re.finditer(r"Warning: (\d+) value\(s\) in (\S+) could not be opened", log)}


class TestResealingStoredSecrets:
    def test_writes_every_legacy_value_as_v2_still_readable_and_does_nothing_the_second_time(self, world, start_target):
        w, conn, owner = world, world["conn"], world["owner"]
        # a session's QAuth refresh token sealed with its purpose key, v1
        conn.execute(
            "insert into sessions (id, user_id, expires_at, idp_refresh_enc) values ('sess-legacy', %s, now() + interval '1 day', %s)",
            (owner.id, box.legacy(SECRETS_KEY, "qauth-refresh", "refresh-1")),
        )
        # a share-link token sealed with the shared key (before purposes), and one with its purpose
        a, b = share_link(w), share_link(w)
        conn.execute(
            "update share_links set token_enc = %s where id = %s", (box.legacy(CONNECTION_KEY, None, a["token"]), a["id"])
        )
        conn.execute(
            "update share_links set token_enc = %s where id = %s",
            (box.legacy(CONNECTION_KEY, "share-link", b["token"]), b["id"]),
        )
        # a saved connection password (no purpose) and a webhook sealed with the shared key
        conn_id = conn.execute(
            "insert into saved_connections (project_id, owner_id, name, dialect, host, port, database, username, password_enc) "
            "values (%s, %s, 'c', 'postgresql', 'db.example.com', 5432, 'd', 'u', %s) returning id",
            (w["project"], owner.id, box.legacy(CONNECTION_KEY, None, "hunter2")),
        ).fetchone()[0]
        conn.execute(
            "insert into drift_settings (diagram_id, connection_id, webhook_url) values (%s, %s, %s)",
            (w["diagram"], conn_id, box.legacy(SECRETS_KEY, None, "https://hooks.example.com/t0ken")),
        )

        first: dict = {}
        start_again(start_target, lambda log: first.update(resealed=resealed(log), unreadable=unreadable(log)))
        assert first["resealed"] == {
            "sessions.idp_refresh_enc": 1,
            "drift_settings.webhook_url": 1,
            "share_links.token_enc": 2,
            "saved_connections.password_enc": 1,
        }
        assert first["unreadable"] == {}

        refresh = conn.execute("select idp_refresh_enc from sessions where id = 'sess-legacy'").fetchone()[0]
        assert refresh.startswith("v3:")
        assert box.decrypt(SECRETS_KEY, "qauth-refresh", refresh, "sess-legacy") == "refresh-1"

        links = dict(conn.execute("select id::text, token_enc from share_links").fetchall())
        assert all(v.startswith("v3:") for v in links.values())
        assert box.decrypt(CONNECTION_KEY, "share-link", links[a["id"]], a["id"]) == a["token"]
        assert box.decrypt(CONNECTION_KEY, "share-link", links[b["id"]], b["id"]) == b["token"]

        password = conn.execute("select password_enc from saved_connections where id = %s", (conn_id,)).fetchone()[0]
        assert password.startswith("v3:")
        assert box.decrypt(CONNECTION_KEY, None, password, str(conn_id)) == "hunter2"

        hook = conn.execute("select webhook_url from drift_settings where diagram_id = %s", (w["diagram"],)).fetchone()[0]
        assert hook.startswith("v3:")
        assert box.decrypt(SECRETS_KEY, "webhook", hook, w["diagram"]) == "https://hooks.example.com/t0ken"

        # the second time there is nothing left to do
        before = conn.execute(
            "select (select idp_refresh_enc from sessions where id = 'sess-legacy'), "
            "(select webhook_url from drift_settings where diagram_id = %s), "
            "(select password_enc from saved_connections where id = %s), "
            "(select string_agg(token_enc, ',' order by id) from share_links)",
            (w["diagram"], conn_id),
        ).fetchone()
        second: dict = {}
        start_again(start_target, lambda log: second.update(resealed=resealed(log), unreadable=unreadable(log)))
        assert second["resealed"] == {} and second["unreadable"] == {}
        after = conn.execute(
            "select (select idp_refresh_enc from sessions where id = 'sess-legacy'), "
            "(select webhook_url from drift_settings where diagram_id = %s), "
            "(select password_enc from saved_connections where id = %s), "
            "(select string_agg(token_enc, ',' order by id) from share_links)",
            (w["diagram"], conn_id),
        ).fetchone()
        assert after == before

    def test_leaves_a_value_that_the_current_key_cannot_open_as_it_was_and_counts_it(self, world, start_target):
        conn = world["conn"]
        foreign = box.legacy("some-other-key-of-32-characters-ok", "qauth-refresh", "SEED")
        conn.execute("update sessions set idp_refresh_enc = %s where id = 'sess-legacy'", (foreign,))
        seen: dict = {}
        start_again(start_target, lambda log: seen.update(resealed=resealed(log), unreadable=unreadable(log)))
        assert seen["resealed"].get("sessions.idp_refresh_enc", 0) == 0
        assert seen["unreadable"] == {"sessions.idp_refresh_enc": 1}
        assert conn.execute("select idp_refresh_enc from sessions where id = 'sess-legacy'").fetchone()[0] == foreign
