"""SEC-055: a session's QAuth refresh token is sealed bound to the session's id (v3), and values sealed before that
(v2, no binding) still open, so live sessions survive the upgrade."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import pytest

from helpers import impl

KEY = "k" * 32


def test_a_bound_token_opens_only_for_its_own_session():
    mod = impl("qbase.auth.qauth_session")
    crypto = impl("qbase.introspect.crypto_box")
    sealed = mod.seal_refresh(KEY, "rt", "sid-a")
    assert sealed.startswith("v3:")
    assert mod.open_refresh(KEY, sealed, "sid-a") == "rt"
    with pytest.raises(crypto.CryptoError):
        mod.open_refresh(KEY, sealed, "sid-b")
    with pytest.raises(crypto.CryptoError):
        mod.open_refresh(KEY, sealed)


def test_a_token_sealed_before_the_binding_still_opens():
    mod = impl("qbase.auth.qauth_session")
    old = mod.seal_refresh(KEY, "rt")
    assert old.startswith("v2:")
    assert mod.open_refresh(KEY, old, "any-session") == "rt"


def test_create_session_seals_the_token_for_the_id_it_stores():
    sessions = impl("qbase.auth.sessions")
    mod = impl("qbase.auth.qauth_session")
    seen: list[dict] = []

    class Tx:
        async def fetch(self, sql, params=None):
            return []

        async def execute(self, sql, params=None):
            seen.append(params or {})
            return 0

    class Db:
        @asynccontextmanager
        async def transaction(self):
            yield Tx()

    made = asyncio.run(
        sessions.create_session(Db(), "u", 1, None, lambda sid: mod.seal_refresh(KEY, "rt", sid))
    )
    row = next(p for p in seen if "enc" in p)
    assert row["id"] == impl("qbase.share.tokens").hash_token(made["token"])
    assert mod.open_refresh(KEY, row["enc"], row["id"]) == "rt"
