"""The linkStatus half of node-reference:server/test/share-active.test.ts (7 of 8 cases; the SQL-versus-code case is black-box in
tests/blackbox/test_share_active.py). White-box: qbase_server.share.active (module not built yet).

Contract chosen: link_status(link, now=None) -> "active" | "off" | "expired" | "revoked", where `link` has the
attributes revoked_at, expires_at (aware datetimes or None) and access. The order is revoked, expired, off; the
instant of expiry already counts as expired.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from helpers import impl

NOW = datetime(2026, 10, 16, 12, 0, 0, tzinfo=timezone.utc)


def at(minutes: int) -> datetime:
    return NOW + timedelta(minutes=minutes)


def status(access: str, expires_at, revoked_at) -> str:
    link = SimpleNamespace(access=access, expires_at=expires_at, revoked_at=revoked_at)
    return impl("qbase_server.share.active").link_status(link, NOW)


class TestLinkStatus:
    @pytest.mark.parametrize(
        "expected,access,expires_at,revoked_at",
        [
            ("active", "anyone", None, None),
            ("active", "signed_in", at(5), None),
            ("off", "off", None, None),
            ("expired", "anyone", at(-5), None),
            # the instant it expires is already too late, as check_link_usable has it
            ("expired", "anyone", NOW, None),
            ("revoked", "anyone", None, at(-1)),
        ],
    )
    def test_is(self, expected, access, expires_at, revoked_at):
        assert status(access, expires_at, revoked_at) == expected

    def test_calls_a_link_that_is_revoked_expired_and_off_revoked_then_expired_then_off(self):
        assert status("off", at(-5), at(-1)) == "revoked"
        assert status("off", at(-5), None) == "expired"
        assert status("off", None, None) == "off"
