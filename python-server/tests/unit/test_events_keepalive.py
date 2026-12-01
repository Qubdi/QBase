"""Port of node-reference:server/test/events-keepalive.test.ts (2 cases). White-box: qbase_server.events (module not built yet).

Contract chosen: listen_client_config(url) -> dict of libpq connection parameters of the LISTEN connection: "conninfo"
is the URL as given, "keepalives" is 1 and "keepalives_idle" is 10 (psycopg passes them to libpq).
"""

from __future__ import annotations

from helpers import impl


def test_asks_the_os_to_probe_it_while_idle():
    config = impl("qbase_server.events").listen_client_config("postgres://u:p@localhost:5432/db")
    assert config["keepalives"] == 1
    assert config["keepalives_idle"] == 10


def test_keeps_the_connection_string_it_was_given():
    config = impl("qbase_server.events").listen_client_config("postgres://u:p@db.internal:5433/app")
    assert config["conninfo"] == "postgres://u:p@db.internal:5433/app"
