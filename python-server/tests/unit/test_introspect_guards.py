"""Port of node-reference:server/test/introspect-guards.test.ts (79 cases). White-box: qbase_server.introspect.* (modules not built yet).

Contract chosen for the Python modules (snake_case of the Node names):
  qbase_server.introspect.readonly_guard
      assert_read_only_sql(sql) -> None, raises UnsafeSqlError (messages: 'multiple' for stacked statements,
      'not a registered' for query_allowlist, the offending name for the denylist, e.g. 'xp_dirtree')
      strip_sql_noise(sql) -> str ; query_allowlist(dict[str, str]) -> check(sql) (whitespace-insensitive match)
  qbase_server.introspect.net_guard
      classify_ip(text) -> 'public'|'loopback'|'private'|'link_local'|'unspecified'|'multicast'|'reserved'
      parse_ipv6(text) -> list[int] (16 bytes) | None ; matches_ip_entry(ip, entry) -> bool
      resolve_allowed_target(host, allow=(), lookup=None) is a coroutine -> {"address", "family"};
      `lookup` is `async def lookup(host) -> [{"address", "family"}]`; raises ForbiddenTargetError
  qbase_server.introspect.crypto_box.CryptoBox(key): encrypt(str) -> 'v2:<salt>:<iv>:<tag>:<data>' (base64 parts),
      decrypt(str) -> str; raises (any Exception) on tampering, 'Unsupported encrypted value' on a bad format or a
      shortened tag, and ValueError('... at least 16 ...') for a short key.
Node's `undefined` has no counterpart; the cases here never needed it.
Every raises-check gets its module imported first, so a missing module cannot pass as "it raised".
"""

from __future__ import annotations

import asyncio
import base64

import pytest

from helpers import impl


def rg():
    return impl("qbase_server.introspect.readonly_guard")


def ng():
    return impl("qbase_server.introspect.net_guard")


def cb():
    return impl("qbase_server.introspect.crypto_box")


class TestAssertReadOnlySql:
    def test_accepts_plain_catalog_selects_with_a_trailing_semicolon_too(self):
        g = rg()
        for ok in [
            "SELECT 1",
            "select * from pg_class;",
            "WITH x AS (SELECT 1 AS a) SELECT a FROM x",
            "SELECT n.nspname, obj_description(c.oid,'pg_class') FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace",
            "SELECT update_rule, delete_referential_action_desc, create_date FROM sys.foreign_keys",
            "  \n SELECT\n 1 -- trailing comment\n",
        ]:
            g.assert_read_only_sql(ok)

    def test_rejects_every_kind_of_write_or_side_effect(self):
        g = rg()
        for bad in [
            "INSERT INTO t VALUES (1)",
            "UPDATE t SET a = 1",
            "DELETE FROM t",
            "DROP TABLE t",
            "ALTER TABLE t ADD c int",
            "CREATE TABLE t (a int)",
            "TRUNCATE t",
            "GRANT ALL ON t TO u",
            "MERGE INTO t USING s ON 1=1 WHEN MATCHED THEN DELETE",
            "EXEC sp_who",
            "EXECUTE xp_cmdshell",
            "CALL do_things()",
            "COPY t TO STDOUT",
            "SELECT * INTO new_table FROM t",
            "WITH d AS (DELETE FROM t RETURNING *) SELECT * FROM d",
            "SELECT pg_sleep(100)",
            "SELECT pg_read_file('/etc/passwd')",
            "SELECT pg_read_binary_file('/etc/passwd')",
            "SELECT pg_ls_dir('/')",
            "SELECT pg_stat_file('/etc/passwd')",
            "SELECT * FROM sp_executesql(N'x')",
            "SELECT 1 WHERE EXISTS (SELECT 1 FROM xp_dirtree('c:\\\\'))",
            "SELECT * FROM xp_fileexist('c:\\\\x')",
            "SET search_path = x",
            "BEGIN",
            "VACUUM",
            "DBCC CHECKDB",
            "SELECT * FROM OPENROWSET('x')",
        ]:
            with pytest.raises(g.UnsafeSqlError):
                g.assert_read_only_sql(bad)

    def test_rejects_stacked_statements(self):
        g = rg()
        with pytest.raises(g.UnsafeSqlError, match="multiple"):
            g.assert_read_only_sql("SELECT 1; SELECT 2")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT 1; DROP TABLE t")

    def test_rejects_anything_that_does_not_start_with_select_or_with(self):
        g = rg()
        for sql in ["", "   ;", "SHOW TABLES", "(SELECT 1)"]:
            with pytest.raises(g.UnsafeSqlError):
                g.assert_read_only_sql(sql)

    def test_is_not_fooled_by_comments_hiding_a_write(self):
        g = rg()
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT 1 /* harmless */ ; DROP TABLE t")
        g.assert_read_only_sql("SELECT 1 /* DROP TABLE */")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("/* x */ DROP TABLE t")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT 1 /* unterminated")

    def test_ignores_keywords_inside_strings_and_quoted_identifiers_but_not_outside_them(self):
        g = rg()
        g.assert_read_only_sql("SELECT 'DROP TABLE t; DELETE' AS x")
        g.assert_read_only_sql('SELECT "delete", [update] FROM t')
        g.assert_read_only_sql("SELECT 'it''s; fine' AS x")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT 'a' ; DELETE FROM t")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("SELECT 'unterminated")

    def test_is_case_insensitive(self):
        g = rg()
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("sElEcT 1; dRoP table t")
        with pytest.raises(g.UnsafeSqlError):
            g.assert_read_only_sql("DeLeTe from t")

    def test_strips_noise_predictably(self):
        assert rg().strip_sql_noise("SELECT 'a' -- c\n, 2") == "SELECT 'x' \n, 2"


CLASSIFY_CASES = [
    ("8.8.8.8", "public"),
    ("1.1.1.1", "public"),
    ("93.184.216.34", "public"),
    ("127.0.0.1", "loopback"),
    ("127.255.255.254", "loopback"),
    ("10.0.0.1", "private"),
    ("172.16.0.1", "private"),
    ("172.31.255.255", "private"),
    ("172.32.0.1", "public"),
    ("192.168.1.1", "private"),
    ("100.64.0.1", "private"),
    ("100.128.0.1", "public"),
    ("169.254.169.254", "link_local"),
    ("0.0.0.0", "unspecified"),
    ("224.0.0.1", "multicast"),
    ("255.255.255.255", "reserved"),
    ("203.0.113.5", "reserved"),
    ("::1", "loopback"),
    ("::", "unspecified"),
    ("fe80::1", "link_local"),
    ("fec0::1", "private"),
    ("feff::1", "private"),
    ("febf::1", "link_local"),
    ("fc00::1", "private"),
    ("fd12:3456::1", "private"),
    ("ff02::1", "multicast"),
    ("2001:db8::1", "reserved"),
    ("2606:4700:4700::1111", "public"),
    ("::ffff:127.0.0.1", "loopback"),
    ("::ffff:10.1.2.3", "private"),
    ("::ffff:8.8.8.8", "public"),
    ("::ffff:7f00:1", "loopback"),
    # IPv4-translated: the IPv4 target sits in the last four bytes
    ("::ffff:0:a00:1", "private"),
    ("::ffff:0:7f00:1", "loopback"),
    ("::ffff:0:a9fe:a9fe", "link_local"),
    ("::ffff:0:808:808", "public"),
    # NAT64: only the well-known 64:ff9b::/96 is decoded; the local-use range hides the IPv4 address in another
    # place, so it is never trusted
    ("64:ff9b::a00:1", "private"),
    ("64:ff9b::808:808", "public"),
    ("64:ff9b:1::808:808", "reserved"),
    ("64:ff9b:1:a00:0:0:808:808", "reserved"),
    ("64:ff9b::a00:1", "private"),
    # IPv4 hidden in transition ranges
    ("2002:7f00:1::1", "reserved"),
    ("2002:a00:1::", "reserved"),
    ("2001:0:4136:e378:8000:63bf:3fff:fdd2", "reserved"),
    ("::7f00:1", "reserved"),
    ("::10.0.0.1", "reserved"),
    ("::808:808", "reserved"),
]


class TestClassifyIp:
    @pytest.mark.parametrize(("ip", "expected"), CLASSIFY_CASES)
    def test_classifies(self, ip, expected):
        assert ng().classify_ip(ip) == expected

    def test_never_trusts_garbage(self):
        assert ng().classify_ip("not-an-ip") == "reserved"
        assert ng().classify_ip("999.1.1.1") == "reserved"

    def test_parses_ipv6_text_forms(self):
        g = ng()
        assert g.parse_ipv6("::1")[15] == 1
        assert len(g.parse_ipv6("1:2:3:4:5:6:7:8")) == 16
        assert list(g.parse_ipv6("::ffff:1.2.3.4")[12:]) == [1, 2, 3, 4]
        assert g.parse_ipv6("1::2::3") is None


class TestMatchesIpEntry:
    def test_matches_exact_ips_and_ipv4_cidrs(self):
        m = ng().matches_ip_entry
        assert m("10.1.2.3", "10.1.2.3") is True
        assert m("10.1.2.3", "10.1.2.4") is False
        assert m("10.1.2.3", "10.0.0.0/8") is True
        assert m("11.1.2.3", "10.0.0.0/8") is False
        assert m("192.168.1.77", "192.168.1.0/24") is True
        assert m("192.168.2.1", "192.168.1.0/24") is False
        assert m("1.2.3.4", "0.0.0.0/0") is True
        assert m("::1", "::1") is True

    def test_ignores_malformed_entries(self):
        m = ng().matches_ip_entry
        assert m("10.0.0.1", "10.0.0.0/33") is False
        assert m("10.0.0.1", "nonsense/8") is False
        assert m("::1", "10.0.0.0/8") is False


def lookup_of(mapping: dict[str, list[str]]):
    async def lookup(host: str):
        return [{"address": a, "family": 6 if ":" in a else 4} for a in mapping.get(host, [])]

    return lookup


def resolve(*args, **kwargs):
    return asyncio.run(ng().resolve_allowed_target(*args, **kwargs))


class TestResolveAllowedTarget:
    def test_allows_public_hosts_and_returns_the_resolved_address_to_connect_to(self):
        r = resolve("db.example.com", [], lookup_of({"db.example.com": ["93.184.216.34"]}))
        assert r == {"address": "93.184.216.34", "family": 4}

    def test_blocks_loopback_private_metadata_and_ipv6_local_targets(self):
        g = ng()
        for ip in ["127.0.0.1", "10.0.0.5", "192.168.0.9", "169.254.169.254", "::1", "fd00::1", "::ffff:127.0.0.1"]:
            with pytest.raises(g.ForbiddenTargetError):
                resolve(ip)

    def test_blocks_a_public_looking_name_that_resolves_to_a_private_address(self):
        g = ng()
        with pytest.raises(g.ForbiddenTargetError):
            resolve("evil.example.com", [], lookup_of({"evil.example.com": ["10.0.0.8"]}))

    def test_does_not_tell_the_caller_which_address_a_blocked_name_resolves_to(self):
        g = ng()
        with pytest.raises(g.ForbiddenTargetError) as info:
            resolve("evil.example.com", [], lookup_of({"evil.example.com": ["10.20.30.40"]}))
        message = str(info.value)
        assert "10.20.30.40" not in message
        assert "evil.example.com" in message
        assert "private address" in message

    def test_blocks_when_only_one_of_several_resolved_addresses_is_private_dns_rebinding_mix(self):
        g = ng()
        with pytest.raises(g.ForbiddenTargetError):
            resolve("mixed.example.com", [], lookup_of({"mixed.example.com": ["93.184.216.34", "127.0.0.1"]}))

    def test_unwraps_bracketed_ipv6_literals_before_classifying_them(self):
        g = ng()
        for ip in ["[::1]", "[fd00::1]", " [::ffff:127.0.0.1] "]:
            with pytest.raises(g.ForbiddenTargetError):
                resolve(ip)
        assert resolve("[2606:4700:4700::1111]")["address"] == "2606:4700:4700::1111"

    def test_blocks_alternative_spellings_of_loopback_that_the_system_resolver_accepts(self):
        g = ng()
        # decimal, shortened, hex and octal forms all mean 127.0.0.1 to getaddrinfo
        for host in ["2130706433", "127.1", "0x7f000001", "0177.0.0.1", "0"]:
            with pytest.raises(g.ForbiddenTargetError):
                resolve(host)

    def test_blocks_hosts_that_do_not_resolve_or_are_empty(self):
        g = ng()
        with pytest.raises(g.ForbiddenTargetError, match="did not resolve"):
            resolve("nope.invalid", [], lookup_of({}))
        with pytest.raises(g.ForbiddenTargetError, match="empty"):
            resolve("  ")

    def test_lets_an_admin_allow_list_a_hostname_an_ip_or_a_cidr(self):
        g = ng()
        lookup = lookup_of({"db.internal": ["10.2.3.4"]})
        assert resolve("db.internal", ["db.internal"], lookup)["address"] == "10.2.3.4"
        assert resolve("db.internal", ["10.2.3.4"], lookup)["address"] == "10.2.3.4"
        assert resolve("db.internal", ["10.0.0.0/8"], lookup)["address"] == "10.2.3.4"
        assert resolve("127.0.0.1", ["127.0.0.1"])["address"] == "127.0.0.1"
        with pytest.raises(g.ForbiddenTargetError):
            resolve("db.internal", ["192.168.0.0/16"], lookup)

    def test_does_not_let_a_cidr_entry_match_as_a_hostname(self):
        g = ng()
        with pytest.raises(g.ForbiddenTargetError):
            resolve("db.internal", ["db.internal/8"], lookup_of({"db.internal": ["10.2.3.4"]}))


class TestCryptoBox:
    @staticmethod
    def box():
        return cb().CryptoBox("a-long-enough-secret-key")

    def test_round_trips_text_including_unicode_and_empty_strings(self):
        box = self.box()
        for s in ["hunter2", "pässwörd ✓ 日本", "", "x" * 5000]:
            assert box.decrypt(box.encrypt(s)) == s

    def test_never_stores_the_plaintext_and_uses_a_fresh_iv_each_time(self):
        box = self.box()
        a = box.encrypt("secret-password")
        b = box.encrypt("secret-password")
        assert "secret-password" not in a
        assert a != b
        assert a.startswith("v2:")

    def test_detects_tampering(self):
        box = self.box()
        enc = box.encrypt("secret-password")
        parts = enc.split(":")
        parts[4] = base64.b64encode(b"tampered-data").decode()
        with pytest.raises(Exception):  # noqa: B017  (the module is already imported by box())
            box.decrypt(":".join(parts))
        flipped = enc[:-2] + ("B=" if enc.endswith("A=") else "A=")
        with pytest.raises(Exception):  # noqa: B017
            box.decrypt(flipped)

    def test_refuses_a_shortened_authentication_tag(self):
        box = self.box()
        parts = box.encrypt("secret-password").split(":")
        parts[3] = base64.b64encode(base64.b64decode(parts[3])[:4]).decode()
        with pytest.raises(Exception, match="Unsupported encrypted value"):
            box.decrypt(":".join(parts))

    def test_fails_with_the_wrong_key(self):
        box = self.box()
        other = cb().CryptoBox("another-long-secret-key!")
        with pytest.raises(Exception):  # noqa: B017
            other.decrypt(box.encrypt("secret-password"))

    def test_rejects_unsupported_formats_and_weak_keys(self):
        box = self.box()
        with pytest.raises(Exception, match="Unsupported"):
            box.decrypt("v2:a:b:c")
        with pytest.raises(Exception):  # noqa: B017
            box.decrypt("garbage")
        with pytest.raises(Exception, match="at least 16"):
            cb().CryptoBox("short")


class TestQueryAllowlist:
    fixed = {
        "one": "SELECT a FROM t WHERE b = $1",
        "two": """
            SELECT c
            FROM u""",
    }

    def check(self):
        return rg().query_allowlist(self.fixed)

    def test_accepts_a_registered_query_whatever_its_whitespace(self):
        check = self.check()
        check(self.fixed["one"])
        check(self.fixed["two"])
        check("SELECT c   FROM\n u")

    def test_refuses_a_harmless_query_nobody_registered(self):
        g = rg()
        check = self.check()
        with pytest.raises(g.UnsafeSqlError, match="not a registered"):
            check("SELECT 1")
        with pytest.raises(g.UnsafeSqlError):
            check("SELECT pg_read_binary_file(1)")

    def test_refuses_a_registered_query_that_was_altered_even_by_one_character(self):
        g = rg()
        check = self.check()
        one = self.fixed["one"]
        with pytest.raises(g.UnsafeSqlError, match="not a registered"):
            check("SELECT a FROM t WHERE b = $2")
        with pytest.raises(g.UnsafeSqlError, match="not a registered"):
            check(f"{one} OR 1 = 1")
        with pytest.raises(g.UnsafeSqlError):
            check(f"{one}; DROP TABLE t")
        with pytest.raises(g.UnsafeSqlError, match="not a registered"):
            check(one.lower())

    def test_still_applies_the_denylist_to_a_registered_query(self):
        g = rg()
        risky = g.query_allowlist({"bad": "SELECT xp_dirtree(1)"})
        with pytest.raises(g.UnsafeSqlError, match="xp_dirtree"):
            risky("SELECT xp_dirtree(1)")
