"""Port of node-reference:server/test/crypto-box-cache.test.ts (9 cases). White-box: qbase.introspect.crypto_box (not built yet).

Contract chosen: `crypto_box_for(secret, purpose=None)` returns one cached CryptoBox per (secret, purpose); a secret shorter
than 16 characters raises ValueError("... at least 16 ..."). `CryptoBox(secret, purpose=None)` has encrypt(plain) -> str,
decrypt(stored) -> str (raises on a wrong key, purpose or format) and decrypt_legacy_shared(stored) -> str (opens a v1 value
sealed with the shared, purpose-less key). The v1 format derives its key with `hashlib.scrypt`; v2 (what encrypt writes)
uses HKDF and never calls it.

Replacements:
  - "never runs scrypt": Node counted calls of a mocked scryptSync; here `hashlib.scrypt` is wrapped by a counter.
  - legacy v1 values are written by tests/blackbox/crypto_box_node.py (the Python test image has no AES-GCM library).
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blackbox"))

import crypto_box_node as node_box

from helpers import impl


def crypto():
    return impl("qbase.introspect.crypto_box")


SECRET = "purpose-secret-16-chars"


class TestCryptoBoxFor:
    def test_makes_one_box_per_secret_however_often_it_is_asked(self):
        first = crypto().crypto_box_for("a-secret-of-16-chars")
        for _ in range(5):
            assert crypto().crypto_box_for("a-secret-of-16-chars") is first

    def test_never_runs_scrypt_for_the_format_it_writes_and_only_once_for_the_old_one(self, monkeypatch):
        mod = crypto()
        calls = [0]
        real = hashlib.scrypt

        def counted(*a, **k):
            calls[0] += 1
            return real(*a, **k)

        monkeypatch.setattr(hashlib, "scrypt", counted)
        box = mod.CryptoBox("a-secret-of-32-chars-or-more-yes!")
        for _ in range(5):
            assert box.decrypt(box.encrypt("x")) == "x"
        assert calls[0] == 0

    def test_runs_scrypt_exactly_once_for_any_number_of_old_values(self, monkeypatch):
        mod = crypto()
        secret = "a-secret-of-32-chars-or-more-yes!"
        olds = [node_box.legacy(secret, "p", plain) for plain in ("one", "two", "three")]
        calls = [0]
        real = hashlib.scrypt

        def counted(*a, **k):
            calls[0] += 1
            return real(*a, **k)

        monkeypatch.setattr(hashlib, "scrypt", counted)
        box = mod.CryptoBox(secret, "p")
        assert [box.decrypt(o) for o in olds] == ["one", "two", "three"]
        assert calls[0] == 1

    def test_keeps_secrets_apart(self):
        mod = crypto()
        a = mod.crypto_box_for("first-secret-16-chars")
        b = mod.crypto_box_for("second-secret-16-chars")
        assert a is not b
        sealed = a.encrypt("hunter2")
        with pytest.raises(crypto().CryptoError):
            b.decrypt(sealed)
        assert a.decrypt(sealed) == "hunter2"

    def test_still_refuses_a_short_secret(self):
        mod = crypto()
        with pytest.raises(ValueError, match="at least 16"):
            mod.crypto_box_for("short")


class TestCryptoBoxPurposes:
    def test_keeps_one_purpose_from_opening_another_purpose_or_the_bare_box(self):
        mod = crypto()
        mfa, hook, bare = mod.CryptoBox(SECRET, "mfa"), mod.CryptoBox(SECRET, "webhook"), mod.CryptoBox(SECRET)
        sealed = mfa.encrypt("seed")
        assert mfa.decrypt(sealed) == "seed"
        with pytest.raises(crypto().CryptoError, match="Unsupported"):
            hook.decrypt(sealed)
        with pytest.raises(crypto().CryptoError, match="Unsupported"):
            bare.decrypt(sealed)

    def test_no_longer_opens_a_value_sealed_before_purposes_existed_through_a_purpose_box(self):
        mod = crypto()
        old = node_box.legacy(SECRET, None, "https://hook.example/t0ken")
        with pytest.raises(crypto().CryptoError, match="Unsupported"):
            mod.CryptoBox(SECRET, "webhook").decrypt(old)
        # the start-up re-seal opens it with the shared key and writes it again
        assert mod.CryptoBox(SECRET, "webhook").decrypt_legacy_shared(old) == "https://hook.example/t0ken"

    def test_opens_values_in_the_v1_format_under_their_own_purpose(self):
        old = node_box.legacy(SECRET, "mfa", "seed")
        assert crypto().CryptoBox(SECRET, "mfa").decrypt(old) == "seed"

    def test_writes_v2_with_a_fresh_salt_for_every_value(self):
        box = crypto().CryptoBox(SECRET, "mfa")
        a = box.encrypt("same").split(":")
        b = box.encrypt("same").split(":")
        assert a[0] == "v2"
        assert len(a) == 5
        assert a[1] != b[1]
        assert a[4] != b[4]

    def test_does_not_mix_cached_boxes_of_different_purposes(self):
        mod = crypto()
        assert mod.crypto_box_for(SECRET, "a") is not mod.crypto_box_for(SECRET, "b")
        assert mod.crypto_box_for(SECRET, "a") is mod.crypto_box_for(SECRET, "a")
