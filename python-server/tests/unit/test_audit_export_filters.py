"""Port of node-reference:server/test/audit-export-filters.test.ts (3 cases). White-box: qbase_server.audit.activity / .export.

Contract chosen: `ExportQuery.model_validate(dict)` and `ActivityQuery.model_validate(dict)` are Pydantic models
(limit and cursor optional); `export_filters(query) -> dict` has the camelCase keys group, action, userId, diagramId,
from, to, saves; dates come back as ISO times with milliseconds and a Z.
"""

from __future__ import annotations

import json

from helpers import impl

ID = "2b0f5c3e-6f43-4d0a-9d8e-0f6f6d7f1a11"


def export():
    return impl("qbase_server.audit.export")


def activity():
    return impl("qbase_server.audit.activity")


class TestExportFilters:
    def test_is_empty_when_nothing_was_filtered(self):
        assert export().export_filters(export().ExportQuery.model_validate({})) == {}
        assert export().export_filters(export().ExportQuery.model_validate({"saves": "show"})) == {}

    def test_names_each_filter_that_was_set_with_dates_as_iso_times(self):
        q = export().ExportQuery.model_validate(
            {
                "group": "users",
                "action": "user.update",
                "userId": ID,
                "diagramId": ID,
                "from": "2026-01-01T00:00:00Z",
                "to": "2026-02-01T00:00:00Z",
                "saves": "hide",
            }
        )
        assert export().export_filters(q) == {
            "group": "users",
            "action": "user.update",
            "userId": ID,
            "diagramId": ID,
            "from": "2026-01-01T00:00:00.000Z",
            "to": "2026-02-01T00:00:00.000Z",
            "saves": "hide",
        }

    def test_stays_inside_the_1_kb_audit_meta_limit_with_every_filter_set(self):
        q = activity().ActivityQuery.model_validate(
            {
                "group": "checks",
                "action": "x" * 60,
                "userId": ID,
                "diagramId": ID,
                "from": "2026-01-01T00:00:00Z",
                "to": "2026-02-01T00:00:00Z",
                "saves": "hide",
            }
        )
        meta = json.dumps({"rows": 50000, "filters": export().export_filters(q)}, separators=(",", ":"))
        assert len(meta.encode()) <= 1024
