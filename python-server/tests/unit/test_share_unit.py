"""Port of node-reference:server/test/share-unit.test.ts (7 cases). White-box: qbase_server.share.tokens and .access (not built yet).

Contract chosen:
  tokens: generate_token() -> 22 URL-safe characters (128 bits), hash_token(token) -> sha256 hex,
          is_well_formed_token(value) -> bool
  access: ShareLinkRow dataclass (id, diagram_id, token_hash, token_enc, access, expires_at, live, created_by,
          created_at, revoked_at; datetimes are timezone-aware) and check_link_usable(link_or_None, user_or_None, now)
          -> dict {"ok": True} or {"ok": False, "reason": "not_found" | "login_required"}; the user is a dict with
          id, email, is_admin, must_change_password, mfa_enabled.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from helpers import impl

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)
USER = {"id": "u", "email": "u@x.co", "is_admin": False, "must_change_password": False, "mfa_enabled": False}


def tokens():
    return impl("qbase_server.share.tokens")


def access():
    return impl("qbase_server.share.access")


def link(**over):
    values = {
        "id": "l1",
        "diagram_id": "d1",
        "token_hash": "h",
        "token_enc": None,
        "access": "anyone",
        "expires_at": None,
        "live": False,
        "created_by": None,
        "created_at": datetime(2025, 1, 1, tzinfo=timezone.utc),
        "revoked_at": None,
        **over,
    }
    return access().ShareLinkRow(**values)


def day(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class TestTokens:
    def test_are_128_bit_url_safe_and_unique(self):
        seen = set()
        for _ in range(200):
            t = tokens().generate_token()
            assert re.fullmatch(r"[A-Za-z0-9_-]{22}", t)
            assert tokens().is_well_formed_token(t) is True
            seen.add(t)
        assert len(seen) == 200

    def test_hash_deterministically_and_never_equal_the_raw_token(self):
        t = tokens().generate_token()
        assert tokens().hash_token(t) == tokens().hash_token(t)
        assert tokens().hash_token(t) != t
        assert re.fullmatch(r"[0-9a-f]{64}", tokens().hash_token(t))

    def test_rejects_malformed_tokens(self):
        for bad in ["", "short", "x" * 23, "a" * 21 + "!", "../etc/passwd"]:
            assert tokens().is_well_formed_token(bad) is False


class TestCheckLinkUsable:
    def test_allows_an_open_link_for_anonymous_visitors(self):
        assert access().check_link_usable(link(), None, NOW)["ok"] is True

    def test_hides_missing_revoked_expired_and_disabled_links_as_not_found(self):
        check = access().check_link_usable
        assert check(None, None, NOW) == {"ok": False, "reason": "not_found"}
        for hidden, who in [
            (link(revoked_at=day("2025-06-01")), None),
            (link(expires_at=day("2025-12-31")), None),
            (link(access="off"), USER),
        ]:
            got = check(hidden, who, NOW)
            assert got["ok"] is False and got["reason"] == "not_found"

    def test_treats_the_expiry_instant_itself_as_expired_and_the_future_as_valid(self):
        check = access().check_link_usable
        assert check(link(expires_at=NOW), None, NOW)["ok"] is False
        assert check(link(expires_at=day("2026-01-02")), None, NOW)["ok"] is True

    def test_asks_anonymous_visitors_to_sign_in_when_required(self):
        check = access().check_link_usable
        signed_in_only = link(access="signed_in")
        assert check(signed_in_only, None, NOW) == {"ok": False, "reason": "login_required"}
        assert check(signed_in_only, USER, NOW)["ok"] is True
