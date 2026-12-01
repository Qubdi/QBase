"""Port of node-reference:server/test/drift-reseal.test.ts (3 cases), black-box.

resealPlaintextWebhooks runs when the server starts (runStartupTasks) and logs "Encrypted N saved webhook URL(s)" when it
changed N > 0. So each case seeds drift_settings with SQL and starts another server process on the same database
(start_target.extra waits until it answers, which is after the start-up tasks); the count Node returned is read from
that log line, the rows from SQL, and sealed values are opened by crypto_box_node.py (the formats of crypto-box.ts).

Differences from Node:
  - the already-sealed URL is a v3 value (sealed for its diagram): the start-up also re-seals v1/v2 webhook values
    (reseal.ts), which Node's single-function call did not, and would rewrite a v2 one.
  - the race case: Node ran two re-seals at once and checked a + b == 1. Two replicas are started at the same moment
    here (each with its own log file) and the counts read from their logs must add up to 1, the row sealed once.
"""

from __future__ import annotations

import re
import threading

import psycopg
import pytest

import crypto_box_node as box
from helpers import Session
from conftest import TEST_SECRETS_KEY as KEY


@pytest.fixture(scope="module")
def world(module_session: Session, database_url: str):
    s = module_session
    owner = s.register_user("owner@example.com")
    with psycopg.connect(database_url, autocommit=True) as conn:
        yield {"s": s, "owner": owner, "conn": conn}


def url_of(w, diagram_id: str):
    return w["conn"].execute("select webhook_url from drift_settings where diagram_id = %s", (diagram_id,)).fetchone()[0]


def encrypted_count(log: str) -> int:
    return sum(int(m[1]) for m in re.finditer(r"Encrypted (\d+) saved webhook URL", log))


class TestSealingWebhookUrlsSavedInPlainText:
    def test_seals_each_plain_url_leaves_sealed_and_empty_ones_alone_and_counts_only_what_it_changed(
        self, world, start_target
    ):
        w, conn = world, world["conn"]
        plain = w["s"].create_diagram(w["owner"], "plain")
        sealed = w["s"].create_diagram(w["owner"], "sealed")
        none = w["s"].create_diagram(w["owner"], "none")
        already = box.encrypt(KEY, "webhook", "https://hooks.example.com/already", sealed)
        conn.execute(
            "insert into drift_settings (diagram_id, webhook_url) values (%s, %s), (%s, %s), (%s, null)",
            (plain, "https://hooks.example.com/secret-token", sealed, already, none),
        )
        with start_target.extra() as t:
            log = t.log.read_text() if t.log else ""
        assert encrypted_count(log) == 1

        now = url_of(w, plain)
        assert now.startswith("v3:")
        # the token no longer sits in the table, and the URL still opens
        assert "secret-token" not in now
        assert box.decrypt(KEY, "webhook", now, plain) == "https://hooks.example.com/secret-token"
        assert url_of(w, sealed) == already
        assert url_of(w, none) is None

    def test_is_safe_to_run_again_nothing_left_to_seal(self, world, start_target):
        before = world["conn"].execute("select diagram_id::text, webhook_url from drift_settings order by 1").fetchall()
        with start_target.extra() as t:
            log = t.log.read_text() if t.log else ""
        assert encrypted_count(log) == 0
        assert world["conn"].execute("select diagram_id::text, webhook_url from drift_settings order by 1").fetchall() == before

    def test_does_not_touch_a_row_that_changed_after_it_was_read(self, world, start_target):
        w, conn = world, world["conn"]
        raced = w["s"].create_diagram(w["owner"], "raced")
        conn.execute(
            "insert into drift_settings (diagram_id, webhook_url) values (%s, %s)", (raced, "https://hooks.example.com/one")
        )
        # a second run at the same moment (another replica) sealing the same row
        errors: list[BaseException] = []
        counts: list[int] = []

        def replica() -> None:
            try:
                with start_target.extra() as t:
                    counts.append(encrypted_count(t.log.read_text() if t.log else ""))
            except BaseException as e:  # noqa: BLE001
                errors.append(e)

        threads = [threading.Thread(target=replica) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert not errors
        assert sum(counts) == 1
        now = url_of(w, raced)
        assert now.startswith("v3:")
        assert box.decrypt(KEY, "webhook", now, raced) == "https://hooks.example.com/one"
