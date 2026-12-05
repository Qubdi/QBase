"""Port of node-reference:server/test/config.test.ts (40 cases). White-box: qbase.config (module not built yet).

Contract chosen: the module exposes the TypeScript names in snake_case, built on pydantic-settings with the same
environment variable names as node-reference:server/src/config.ts:
  - load_config(env: dict[str, str]) -> config object (attributes are the Config keys in snake_case: trust_proxy,
    cookie_secure, qauth_url, qauth_client_id, secrets_key, connection_key, database_url, introspect_allow_hosts,
    webhook_allow_hosts, cors_origin, session_days, auth_max_failures, port, snapshot_keep, log_level,
    db_statement_timeout_seconds, host, sse_heartbeat_seconds, introspect_allow_privileged). The env dict is the whole
    environment (the process environment is never read); a missing/invalid value raises ConfigError, whose message
    is the Node one ("Invalid configuration:\\n  - ..." listing every problem at once).
  - parse_trust_proxy(value: str | None) -> False | True | int | list[str]
  - parse_cookie_secure(value: str | None) -> True | False | "auto"
  - startup_warnings(config) -> list[str]
  - ConfigError (exception class), DUMMY_DB_PASSWORD, DUMMY_CONNECTION_KEY (str constants)
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from helpers import impl

REPO_ROOT = Path(__file__).resolve().parents[2]
SERVER_DIR = REPO_ROOT / "server"


def cfg():
    return impl("qbase.config")


def config_error():
    return cfg().ConfigError


def load_config_from(env: dict):
    return cfg().load_config(env)


def load_config(env: dict | None = None):
    """`load_config` with the settings that have no default: the database and QAuth."""
    return load_config_from(
        {
            "DATABASE_URL": "postgres://u:p@localhost:5432/db",
            "QAUTH_URL": "https://qauth.example.com",
            "QAUTH_CLIENT_ID": "c_qbase",
            "SECRETS_KEY": "k" * 32,
            **(env or {}),
        }
    )


def parse_trust_proxy(value):
    return cfg().parse_trust_proxy(value)


def parse_cookie_secure(value):
    return cfg().parse_cookie_secure(value)


def startup_warnings(config):
    return cfg().startup_warnings(config)


def read_settings(path: Path) -> dict[str, str]:
    """the NAME=value lines of an example settings file"""
    text = path.read_text(encoding="utf8")
    out: dict[str, str] = {}
    for line in text.split("\n"):
        if re.match(r"^[A-Z_]+=", line):
            i = line.index("=")
            out[line[:i]] = line[i + 1 :]
    return out


class TestParseTrustProxy:
    def test_trusts_nothing_by_default(self):
        assert parse_trust_proxy(None) is False
        assert parse_trust_proxy("") is False
        assert parse_trust_proxy("false") is False

    def test_reads_true_a_hop_count_or_an_address_list(self):
        assert parse_trust_proxy("true") is True
        two = parse_trust_proxy("2")
        assert two == 2 and not isinstance(two, bool)
        assert parse_trust_proxy("10.0.0.1, 192.168.0.0/16") == ["10.0.0.1", "192.168.0.0/16"]

    def test_is_part_of_the_loaded_config(self):
        one = load_config({"TRUST_PROXY": "1"}).trust_proxy
        assert one == 1 and not isinstance(one, bool)
        assert load_config({"TRUST_PROXY": "10.0.0.1"}).trust_proxy == ["10.0.0.1"]
        assert load_config({}).trust_proxy is False

    def test_refuses_true_which_would_believe_a_header_any_visitor_can_send(self):
        with pytest.raises(config_error()):
            load_config({"TRUST_PROXY": "true"})
        with pytest.raises(config_error(), match=r"TRUST_PROXY=true trusts an X-Forwarded-For header"):
            load_config({"TRUST_PROXY": " true "})


class TestCookieSecure:
    def test_accepts_true_false_and_auto_in_any_case_and_an_empty_value(self):
        assert load_config({"COOKIE_SECURE": "TRUE"}).cookie_secure is True
        assert load_config({"COOKIE_SECURE": "false"}).cookie_secure is False
        assert load_config({"COOKIE_SECURE": "auto"}).cookie_secure == "auto"
        assert load_config({"COOKIE_SECURE": ""}).cookie_secure == "auto"
        assert load_config({}).cookie_secure == "auto"

    def test_refuses_a_typo_instead_of_quietly_meaning_auto(self):
        for bad in ["ture", "yes", "1"]:
            with pytest.raises(config_error(), match=r"COOKIE_SECURE must be one of true, false, auto"):
                load_config({"COOKIE_SECURE": bad})


class TestParseCookieSecure:
    def test_reads_true_and_false_and_falls_back_to_auto(self):
        assert parse_cookie_secure("true") is True
        assert parse_cookie_secure(" FALSE ") is False
        assert parse_cookie_secure(None) == "auto"
        assert parse_cookie_secure("") == "auto"
        assert parse_cookie_secure("auto") == "auto"
        assert parse_cookie_secure("yes") == "auto"


class TestQauthSettings:
    def test_are_required_qauth_is_the_only_sign_in(self):
        with pytest.raises(config_error(), match=re.compile(r"QAUTH_URL.*QAUTH_CLIENT_ID.*SECRETS_KEY", re.DOTALL)):
            load_config_from({"DATABASE_URL": "postgres://u:p@localhost:5432/db"})
        with pytest.raises(config_error(), match=r"QAUTH_URL"):
            load_config({"QAUTH_URL": ""})
        with pytest.raises(config_error(), match=r"QAUTH_URL"):
            load_config({"QAUTH_URL": "qauth.example.com"})
        with pytest.raises(config_error(), match=r"QAUTH_CLIENT_ID"):
            load_config({"QAUTH_CLIENT_ID": "  "})

    def test_are_read_trimmed_and_the_address_loses_its_trailing_slashes(self):
        c = load_config({"QAUTH_URL": " https://qauth.example.com// ", "QAUTH_CLIENT_ID": " c_1 "})
        assert c.qauth_url == "https://qauth.example.com"
        assert c.qauth_client_id == "c_1"

    def test_the_admin_email_is_optional_and_read_trimmed_and_lowercased(self):
        assert load_config().admin_email == ""
        assert load_config({"ADMIN_EMAIL": " DBA@Corp.Test "}).admin_email == "dba@corp.test"
        assert load_config({"QBASE_ADMIN_EMAIL": "dba@corp.test"}).admin_email == "dba@corp.test"

    def test_take_the_connection_key_as_the_secrets_key_when_secrets_key_is_not_set(self):
        key = "c" * 32
        c = load_config_from(
            {
                "DATABASE_URL": "postgres://u:p@localhost:5432/db",
                "QAUTH_URL": "https://qauth.example.com",
                "QAUTH_CLIENT_ID": "c_qbase",
                "CONNECTION_KEY": key,
            }
        )
        assert c.secrets_key == key

    def test_no_longer_read_the_removed_local_sign_in_settings(self):
        c = load_config(
            {
                "SETUP_TOKEN": "x",
                "ALLOW_OPEN_BOOTSTRAP": "true",
                "MFA_ENABLED": "nonsense",
                "MFA_WINDOW_STEPS": "99",
                "AUTH_PROVIDER": "ldap",
            }
        )
        # toHaveProperty -> hasattr, on the snake_case attribute names
        assert not hasattr(c, "setup_token")
        assert not hasattr(c, "mfa_enabled")
        assert not hasattr(c, "auth_provider")


class TestBootTimeValidation:
    def test_refuses_a_numeric_setting_that_is_not_a_whole_number_in_range(self):
        for env in [
            {"AUTH_MAX_FAILURES": "ten"},
            {"AUTH_MAX_FAILURES": "0"},
            {"AUTH_LOCKOUT_MINUTES": "1.5"},
            {"PORT": "70000"},
            {"DB_POOL_MAX": "-3"},
            {"SESSION_DAYS": "NaN"},
            # beyond what a datetime can hold, so an expiry would overflow
            {"SESSION_DAYS": "99999999999"},
            {"SESSION_DAYS": "3651"},
        ]:
            with pytest.raises(config_error()):
                load_config(env)  # the failing env is in the traceback locals

    def test_accepts_the_longest_session_a_year_count_allows(self):
        assert load_config({"SESSION_DAYS": "3650"}).session_days == 3650
        # and an expiry that long is a real date (Number.isNaN(Date) -> no OverflowError)
        before = datetime.now(UTC)
        expiry = before + timedelta(days=3650)
        assert expiry - before == timedelta(days=3650)
        assert expiry.year >= before.year + 9

    class TestIntrospectAllowHosts:
        @staticmethod
        def hosts(value: str):
            return load_config({"INTROSPECT_ALLOW_HOSTS": value}).introspect_allow_hosts

        def test_accepts_host_names_ip_addresses_and_ranges_that_are_not_huge(self):
            assert self.hosts("db.internal, 10.1.0.5 ,192.168.0.0/16,::1,localhost") == [
                "db.internal",
                "10.1.0.5",
                "192.168.0.0/16",
                "::1",
                "localhost",
            ]
            assert self.hosts("10.0.0.0/8") == ["10.0.0.0/8"]
            assert self.hosts("") == []

        def test_refuses_a_range_wider_than_slash_8_which_would_allow_most_of_the_internet(self):
            for entry in ["0.0.0.0/0", "10.0.0.0/7", "128.0.0.0/1"]:
                with pytest.raises(config_error(), match=r"too wide"):
                    self.hosts(entry)

        def test_refuses_entries_that_can_only_be_typos_and_says_which(self):
            for entry in ["*", "https://db.internal", "db internal", "10.0.0.0/33", "10.0.0.0/x", "999.1.1.1/24", "a/b/c", "-bad"]:
                with pytest.raises(config_error()):
                    self.hosts(entry)
            with pytest.raises(config_error(), match=r'INTROSPECT_ALLOW_HOSTS entry "\*"'):
                self.hosts("good.example,*")

    class TestWebhookAllowHosts:
        def test_is_its_own_list_validated_like_the_database_one(self):
            c = load_config({"INTROSPECT_ALLOW_HOSTS": "db.internal", "WEBHOOK_ALLOW_HOSTS": "hooks.internal, 10.1.0.5"})
            assert c.introspect_allow_hosts == ["db.internal"]
            assert c.webhook_allow_hosts == ["hooks.internal", "10.1.0.5"]
            assert load_config({}).webhook_allow_hosts == []
            with pytest.raises(config_error(), match=r'WEBHOOK_ALLOW_HOSTS entry "\*"'):
                load_config({"WEBHOOK_ALLOW_HOSTS": "*"})

    class TestCorsOrigin:
        @staticmethod
        def origin(value: str):
            return load_config({"CORS_ORIGIN": value}).cors_origin

        def test_accepts_one_exact_origin_or_nothing(self):
            assert self.origin("http://localhost:5173") == "http://localhost:5173"
            assert self.origin("https://editor.example.com") == "https://editor.example.com"
            assert self.origin("") is None
            assert load_config({}).cors_origin is None

        def test_refuses_a_value_that_could_never_match_a_browser_origin_and_says_so(self):
            for value in [
                "*",
                "https://editor.example.com/",
                "https://editor.example.com/app",
                "editor.example.com",
                "ftp://editor.example.com",
                "https://a.example.com,https://b.example.com",
            ]:
                with pytest.raises(config_error()):
                    self.origin(value)
            with pytest.raises(config_error(), match=r"CORS_ORIGIN must be one exact origin"):
                self.origin("*")

    def test_names_every_bad_setting_at_once(self):
        with pytest.raises(config_error(), match=r"PORT[\s\S]*SESSION_DAYS"):
            load_config({"PORT": "x", "SESSION_DAYS": "y"})

    def test_treats_an_empty_value_as_unset_and_keeps_valid_numbers(self):
        c = load_config({"AUTH_MAX_FAILURES": "", "PORT": "8080", "SNAPSHOT_KEEP": "0"})
        assert c.auth_max_failures == 10
        assert c.port == 8080
        assert c.snapshot_keep == 0

    def test_reads_the_log_level_ignoring_case_and_defaults_to_info(self):
        assert load_config().log_level == "info"
        assert load_config({"LOG_LEVEL": ""}).log_level == "info"
        assert load_config({"LOG_LEVEL": " Debug "}).log_level == "debug"
        assert load_config({"LOG_LEVEL": "silent"}).log_level == "silent"

    def test_refuses_a_log_level_the_logger_does_not_know_as_a_configuration_error(self):
        with pytest.raises(config_error()):
            load_config({"LOG_LEVEL": "verbose"})
        with pytest.raises(
            config_error(),
            match=r'LOG_LEVEL must be one of fatal, error, warn, info, debug, trace, silent \(got "verbose"\)',
        ):
            load_config({"LOG_LEVEL": "verbose"})

    def test_limits_database_statements_to_two_minutes_unless_told_otherwise(self):
        assert load_config().db_statement_timeout_seconds == 120
        assert load_config({"DB_STATEMENT_TIMEOUT_SECONDS": "30"}).db_statement_timeout_seconds == 30
        assert load_config({"DB_STATEMENT_TIMEOUT_SECONDS": "0"}).db_statement_timeout_seconds == 0
        with pytest.raises(config_error()):
            load_config({"DB_STATEMENT_TIMEOUT_SECONDS": "-1"})

    def test_refuses_an_encryption_key_under_16_characters(self):
        with pytest.raises(config_error(), match=r"SECRETS_KEY must be at least 16"):
            load_config({"SECRETS_KEY": "short"})
        with pytest.raises(config_error(), match=r"CONNECTION_KEY must be at least 16"):
            load_config({"CONNECTION_KEY": "short"})
        load_config({"SECRETS_KEY": "k" * 32})  # not.toThrow

    def test_refuses_a_key_of_16_to_31_characters_unless_allow_short_keys_is_set(self):
        short = "k" * 16
        with pytest.raises(config_error(), match=r"SECRETS_KEY must be at least 32 characters"):
            load_config({"SECRETS_KEY": short})
        with pytest.raises(config_error(), match=r"CONNECTION_KEY must be at least 32"):
            load_config({"CONNECTION_KEY": "k" * 31})
        load_config({"SECRETS_KEY": short, "ALLOW_SHORT_KEYS": "1"})  # not.toThrow
        load_config({"SECRETS_KEY": short, "ALLOW_SHORT_KEYS": "true"})  # not.toThrow
        with pytest.raises(config_error()):
            load_config({"SECRETS_KEY": short, "ALLOW_SHORT_KEYS": "0"})
        # the flag does not lower the floor of 16
        with pytest.raises(config_error(), match=r"at least 16"):
            load_config({"SECRETS_KEY": "short", "ALLOW_SHORT_KEYS": "1"})


class TestConnectionAndListeningDefaults:
    def test_has_no_built_in_database_url(self):
        with pytest.raises(config_error(), match=r"DATABASE_URL is required"):
            load_config_from({})
        with pytest.raises(config_error(), match=r"DATABASE_URL is required"):
            load_config_from({"DATABASE_URL": "  "})
        assert load_config({"DATABASE_URL": "postgres://a:b@db/x"}).database_url == "postgres://a:b@db/x"

    def test_listens_on_loopback_unless_host_says_otherwise(self):
        assert load_config().host == "127.0.0.1"
        assert load_config({"HOST": "0.0.0.0"}).host == "0.0.0.0"


class TestServerLimitDefaults:
    def test_the_defaults_and_the_megabyte_setting_of_the_body_limits_and_snapshot_numbers(self):
        c = load_config()
        assert (c.diagram_body_limit, c.body_limit) == (25 * 1024 * 1024, 1024 * 1024)
        assert (c.snapshot_keep, c.auto_publish_coalesce_seconds) == (200, 300)
        assert load_config({"DIAGRAM_BODY_LIMIT_MB": "8"}).diagram_body_limit == 8 * 1024 * 1024
        assert impl("qbase.diagrams.routes").MAX_LISTED_VERSIONS == 500

    def test_the_listening_connection_asks_the_os_to_probe_it_and_keeps_the_url_it_was_given(self):
        url = "postgres://u:p@db.internal:5433/app"
        assert impl("qbase.events").listen_client_config(url) == {"conninfo": url, "keepalives": 1, "keepalives_idle": 10}


class TestTheExampleSettingsFile:
    # server/.env.example, read per test

    def test_holds_no_usable_database_password_only_a_placeholder_to_replace(self):
        settings = read_settings(SERVER_DIR / ".env.example")
        url = settings.get("QBASE_DATABASE_URL", "")
        assert ":<POSTGRES_PASSWORD>@" in url
        assert not re.search(r"qbase:qbase@", url)

    def test_leaves_every_key_and_password_blank(self):
        settings = read_settings(SERVER_DIR / ".env.example")
        for name, value in settings.items():
            if re.search(r"(KEY|SECRET|PASSWORD)$", name):
                assert value == "", name


# the bundled QAuth's secrets: dummies like the two above, so Compose starts straight away
QAUTH_DUMMIES = ("QAUTH_POSTGRES_PASSWORD", "QAUTH_SECRET_KEY")


class TestTheRepositorysExampleSettingsFile:
    def test_ships_dummy_values_for_the_two_secrets_compose_requires_and_blank_for_every_other_key_and_password(self):
        settings = read_settings(REPO_ROOT / ".env.example")
        for name in ["QBASE_POSTGRES_PASSWORD", "QBASE_CONNECTION_KEY", "MSSQL_SA_PASSWORD"]:
            assert name in settings, name
        # QBase starts straight away on the dummies; the server warns while they are in use
        assert settings.get("QBASE_POSTGRES_PASSWORD") == cfg().DUMMY_DB_PASSWORD
        assert settings.get("QBASE_CONNECTION_KEY") == cfg().DUMMY_CONNECTION_KEY
        for name, value in settings.items():
            if re.search(r"(KEY|SECRET|PASSWORD)$", name) and name not in ("QBASE_POSTGRES_PASSWORD", "QBASE_CONNECTION_KEY") + QAUTH_DUMMIES:
                assert value == "", name

    def test_has_a_dummy_key_the_server_accepts_without_allow_short_keys(self):
        assert len(cfg().DUMMY_CONNECTION_KEY) >= 32
        load_config({"CONNECTION_KEY": cfg().DUMMY_CONNECTION_KEY})  # not.toThrow

    def test_has_the_same_dummy_values_as_run_sh_which_replaces_them_with_random_ones(self):
        run_sh = (REPO_ROOT / "run.sh").read_text(encoding="utf8")
        assert f"DUMMY_POSTGRES_PASSWORD={cfg().DUMMY_DB_PASSWORD}\n" in run_sh
        assert f"DUMMY_CONNECTION_KEY={cfg().DUMMY_CONNECTION_KEY}\n" in run_sh

    def test_turns_the_bundled_qauths_database_provisioning_on_and_leaves_its_admin_url_unset(self):
        settings = read_settings(REPO_ROOT / ".env.example")
        assert settings.get("QAUTH_DB_PROVISION") == "true"
        # docker-compose.yaml builds QAUTH_DB_ADMIN_URL itself unless the name is set in .env, and a name that is set but
        # empty means "pass none" (provisioning off): an uncommented empty line here would switch the default off
        assert "QAUTH_DB_ADMIN_URL" not in settings
        assert settings.get("QAUTH_POSTGRES_DB") == "qauth" and settings.get("QAUTH_POSTGRES_USER") == "qauth"


class TestTheComposeFile:
    def compose(self) -> str:
        return (REPO_ROOT / "docker-compose.yaml").read_text(encoding="utf8")

    def test_asks_for_no_qauth_value_when_compose_loads_it(self):
        """Compose checks the whole file even when only one service is started, so a required QAuth value
        (`${QAUTH_X:?...}`) would stop `docker compose up -d --no-deps app` (a QAuth you run yourself, which has none of
        them) with an error about a QAuth that is not running. What the bundled QAuth cannot start without is checked
        where it starts."""
        assert re.findall(r"\$\{QAUTH_\w+:\?", self.compose()) == []

    def test_makes_qauths_database_inside_qauth_not_in_a_container_of_its_own(self):
        text = self.compose()
        assert "qauth-db-init" not in text
        assert "QAUTH_DB_PROVISION: ${QAUTH_DB_PROVISION:-true}" in text
        # `-` and not `:-`: a name set to nothing in .env stays nothing, which is how provisioning is switched off cleanly
        assert "QAUTH_DB_ADMIN_URL: ${QAUTH_DB_ADMIN_URL-" in text


class TestStartupWarnings:
    def test_warns_when_the_cookie_flag_is_auto_and_no_proxy_is_trusted(self):
        warnings = startup_warnings(load_config({}))
        assert len(warnings) == 1
        assert re.search(r"COOKIE_SECURE=auto and TRUST_PROXY is not set", warnings[0])

    def test_is_quiet_once_a_proxy_is_trusted_or_the_flag_is_fixed(self):
        assert startup_warnings(load_config({"TRUST_PROXY": "1"})) == []
        assert startup_warnings(load_config({"TRUST_PROXY": "10.0.0.1"})) == []
        assert startup_warnings(load_config({"COOKIE_SECURE": "true"})) == []
        assert startup_warnings(load_config({"COOKIE_SECURE": "false"})) == []

    def test_warns_about_an_encryption_key_shorter_than_32_characters_once_per_value(self):
        quiet = {"COOKIE_SECURE": "true"}
        short = "k" * 16
        allow = {"ALLOW_SHORT_KEYS": "1"}
        one = startup_warnings(load_config({**quiet, **allow, "CONNECTION_KEY": short}))
        assert len(one) == 1
        assert re.search(r"^CONNECTION_KEY is 16 characters; use at least 32", one[0])
        assert short not in one[0]
        two = startup_warnings(load_config({**quiet, **allow, "CONNECTION_KEY": "c" * 40, "SECRETS_KEY": short}))
        assert len(two) == 1
        assert re.search(r"^SECRETS_KEY is 16 characters", two[0])
        assert startup_warnings(load_config({**quiet, "CONNECTION_KEY": "c" * 32})) == []

    def test_warns_while_the_dummy_key_or_database_password_from_env_example_is_in_use(self):
        quiet = {"COOKIE_SECURE": "true"}
        dummy_key = cfg().DUMMY_CONNECTION_KEY
        dummy_pw = cfg().DUMMY_DB_PASSWORD
        key = startup_warnings(load_config({**quiet, "CONNECTION_KEY": dummy_key}))
        # SECRETS_KEY falls back to CONNECTION_KEY: still one warning
        assert len(key) == 1
        assert re.search(r"^CONNECTION_KEY is the dummy value from \.env\.example", key[0])
        assert dummy_key not in key[0]

        secrets = startup_warnings(load_config({**quiet, "CONNECTION_KEY": "c" * 40, "SECRETS_KEY": dummy_key}))
        assert len(secrets) == 1
        assert re.search(r"^SECRETS_KEY is the dummy value", secrets[0])

        db = startup_warnings(load_config({**quiet, "DATABASE_URL": f"postgres://qbase:{dummy_pw}@db:5432/qbase"}))
        assert len(db) == 1
        assert re.search(r"^The database password is the dummy value", db[0])
        assert dummy_pw not in db[0]

        assert (
            startup_warnings(
                load_config(
                    {
                        **quiet,
                        "CONNECTION_KEY": "c" * 40,
                        "DATABASE_URL": "postgres://qbase:another-password@db:5432/qbase",
                    }
                )
            )
            == []
        )


class TestSseHeartbeatSeconds:
    def test_defaults_to_25_and_takes_any_value_from_1_to_3600(self):
        assert load_config({}).sse_heartbeat_seconds == 25
        assert load_config({"SSE_HEARTBEAT_SECONDS": "1"}).sse_heartbeat_seconds == 1
        assert load_config({"SSE_HEARTBEAT_SECONDS": "3600"}).sse_heartbeat_seconds == 3600

    def test_refuses_a_value_that_would_overflow_the_timer_behind_it(self):
        # above 2147483 seconds setInterval turns the delay into 1 ms ticks; the cap of 3600 is kept in Python
        with pytest.raises(config_error()):
            load_config({"SSE_HEARTBEAT_SECONDS": "2147484"})
        with pytest.raises(config_error()):
            load_config({"SSE_HEARTBEAT_SECONDS": "3601"})
        with pytest.raises(config_error()):
            load_config({"SSE_HEARTBEAT_SECONDS": "0"})


class TestIntrospectAllowPrivileged:
    def test_is_off_unless_it_is_exactly_1(self):
        assert load_config().introspect_allow_privileged is False
        assert load_config({"INTROSPECT_ALLOW_PRIVILEGED": ""}).introspect_allow_privileged is False
        assert load_config({"INTROSPECT_ALLOW_PRIVILEGED": "true"}).introspect_allow_privileged is False
        assert load_config({"INTROSPECT_ALLOW_PRIVILEGED": "1"}).introspect_allow_privileged is True

