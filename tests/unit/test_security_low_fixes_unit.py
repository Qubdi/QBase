"""Port of node-reference:server/test/security-low-fixes.test.ts (20 cases: 2+2+4+9 parametrized rows+3). White-box:
qbase.auth.sessions, qbase.introspect.crypto_box, qbase.introspect.net_guard,
qbase.introspect.readonly_guard, qbase.lib.rate_key (module not built yet).

Contract chosen (snake_case of the Node names; see also tests/unit/test_introspect_guards.py):
  qbase.lib.rate_key.address_key(ip) -> str
  qbase.auth.sessions.session_token_of(cookies: dict, secure=False) -> str | None
  qbase.introspect.readonly_guard: assert_read_only_sql(sql) raises UnsafeSqlError; strip_sql_noise(sql) -> str
  qbase.introspect.net_guard.classify_ip(ip) -> 'public' | 'reserved' | ...
  qbase.introspect.crypto_box.CryptoBox(secret, purpose=None): encrypt(plain, context=None) -> str
      ('v3:...' with a context, 'v2:...' without); decrypt(sealed, context=None) -> str; any Exception on a wrong or
      missing context or another purpose.
Node's `expect(fn).not.toThrow()` is a plain call; `toThrow()` is pytest.raises on the module's UnsafeSqlError (or
Exception for the box). Every raises-check imports its module first, so a missing module cannot pass as "it raised".
"""

from __future__ import annotations

import pytest

from helpers import impl

SECRET = "a-secret-of-32-chars-or-more-yes!"

CLASSIFY_CASES = [
    ("100::1", "reserved"),
    ("100:0:0:1::1", "public"),
    ("5f00::1", "reserved"),
    ("5f01::1", "public"),
    ("3fff::1", "reserved"),
    ("3fff:0fff::1", "reserved"),
    ("3fff:1000::1", "public"),
    ("192.88.99.1", "reserved"),
    ("192.88.98.1", "public"),
]

DANGEROUS_FUNCTIONS = [
    "set_config('a','b',false)",
    "pg_terminate_backend(1)",
    "pg_cancel_backend(1)",
    "pg_reload_conf()",
    "pg_advisory_lock(1)",
    "lo_unlink(1)",
    "lo_put(1,0,'x')",
    "nextval('s')",
]


def rg():
    return impl("qbase.introspect.readonly_guard")


def address_key(ip: str) -> str:
    return impl("qbase.lib.rate_key").address_key(ip)


def token_of(*args):
    return impl("qbase.auth.sessions").session_token_of(*args)


def box(purpose: str = "share-link"):
    return impl("qbase.introspect.crypto_box").CryptoBox(SECRET, purpose)


class TestAddressKeySec038:
    def test_counts_an_ipv6_client_by_its_64(self):
        a = address_key("2001:db8:1:2:aaaa:bbbb:cccc:dddd")
        b = address_key("2001:db8:1:2::1")
        assert a == b
        assert a == "2001:db8:1:2::/64"
        assert address_key("2001:db8:1:3::1") != a

    def test_leaves_ipv4_alone_and_reads_a_mapped_ipv4_address_as_ipv4(self):
        assert address_key("203.0.113.9") == "203.0.113.9"
        assert address_key("::ffff:203.0.113.9") == "203.0.113.9"


class TestSessionTokenOfSec039:
    BOTH = {"__Host-qbase_session": "host", "qbase_session": "plain"}

    def test_over_https_takes_only_the_host_cookie(self):
        assert token_of(self.BOTH, True) == "host"
        assert token_of({"qbase_session": "plain"}, True) is None  # Node's undefined

    def test_over_plain_http_keeps_the_old_order(self):
        assert token_of(self.BOTH) == "host"
        assert token_of({"qbase_session": "plain"}) == "plain"


class TestReadOnlyGuardScannerSec043Sec044:
    def test_refuses_dollar_quoted_text_which_hides_and_keywords_from_the_scanner(self):
        g = rg()
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT $$ ; drop table t; $$")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT $a$x$a$")

    def test_still_accepts_a_1_parameter_and_a_dollar_inside_a_literal(self):
        g = rg()
        g.assert_read_only_sql("SELECT 1 WHERE a = $1")
        g.assert_read_only_sql("SELECT '$$'")

    def test_reads_e_quoted_text_as_one_string_so_a_following_semicolon_is_seen(self):
        g = rg()
        assert g.strip_sql_noise("SELECT E'a\\'b' ") == "SELECT E'x' "
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT E'\\''; DELETE FROM t; --'")
        # without the E a backslash is plain text
        g.assert_read_only_sql("SELECT 'a\\'")

    def test_refuses_functions_that_change_the_server_or_hold_it_up(self):
        g = rg()
        for fn in DANGEROUS_FUNCTIONS:
            with pytest.raises(g.UnsafeSqlError):
                g.assert_read_only_sql(f"SELECT {fn}")


class TestClassifyIpSpecialUseRangesSec045:
    @pytest.mark.parametrize(("ip", "expected"), CLASSIFY_CASES)
    def test_is(self, ip, expected):
        assert impl("qbase.introspect.net_guard").classify_ip(ip) == expected


class TestCryptoBoxContextBindingSec046:
    def test_opens_a_value_only_with_the_context_it_was_sealed_with(self):
        b = box()
        sealed = b.encrypt("token", "row-1")
        assert sealed.startswith("v3:")
        assert b.decrypt(sealed, "row-1") == "token"
        error = impl("qbase.introspect.crypto_box").CryptoError
        with pytest.raises(error):
            b.decrypt(sealed, "row-2")
        with pytest.raises(error):
            b.decrypt(sealed)

    def test_still_writes_and_reads_v2_without_a_context(self):
        b = box()
        sealed = b.encrypt("x")
        assert sealed.startswith("v2:")
        assert b.decrypt(sealed) == "x"
        assert b.decrypt(sealed, "anything") == "x"

    def test_does_not_open_a_value_sealed_for_another_purpose_with_the_same_context(self):
        b = box()
        other = box("webhook")
        sealed = b.encrypt("x", "row-1")
        with pytest.raises(impl("qbase.introspect.crypto_box").CryptoError, match="Unsupported"):
            other.decrypt(sealed, "row-1")
