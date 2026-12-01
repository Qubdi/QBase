"""Port of node-reference:server/test/p8-dat-server-limits.test.ts (5 cases). White-box: qbase_server.config and
qbase_server.diagrams.routes (modules not built yet).

Contract chosen: `load_config(env: dict[str, str])` returns an object with `diagram_body_limit`, `body_limit`,
`snapshot_keep`, `auto_publish_coalesce_seconds` (snake_case of Node's names; sizes in bytes); `MAX_LISTED_VERSIONS`
is a module constant of qbase_server.diagrams.routes. The QAuth settings are required (as in Node's QAUTH_ENV).
"""

from __future__ import annotations

from helpers import impl

QAUTH_ENV = {"QAUTH_URL": "https://qauth.example.com", "QAUTH_CLIENT_ID": "c_qbase_test", "SECRETS_KEY": "k" * 32}
BASE = {"DATABASE_URL": "postgres://u:p@localhost:5432/db", **QAUTH_ENV}


def config(**extra: str):
    return impl("qbase_server.config").load_config({**BASE, **extra})


class TestDat075TheContentBodyLimit:
    def test_is_25_mb_for_a_diagram_by_default_and_1_mb_for_ordinary_routes(self):
        c = config()
        assert c.diagram_body_limit == 25 * 1024 * 1024
        assert c.body_limit == 1024 * 1024

    def test_can_be_set_in_megabytes(self):
        assert config(DIAGRAM_BODY_LIMIT_MB="8").diagram_body_limit == 8 * 1024 * 1024


class TestDat076Dat077Dat081SnapshotNumbers:
    def test_keeps_the_newest_200_snapshots_by_default(self):
        assert config().snapshot_keep == 200

    def test_auto_publish_merges_saves_that_come_within_five_minutes_by_default(self):
        assert config().auto_publish_coalesce_seconds == 300

    def test_the_version_list_returns_at_most_500_versions(self):
        assert impl("qbase_server.diagrams.routes").MAX_LISTED_VERSIONS == 500
