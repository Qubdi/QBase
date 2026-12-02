"""Tests about the settings that are not part of the Node suite's config.test.ts (tests/unit/test_config_unit.py keeps exactly its cases,
which tests/_spec/check_ports.py counts): the QBASE_ prefix, and the bundled QAuth's dummies in .env.example."""

from __future__ import annotations

import re

import pytest
from test_config_unit import REPO_ROOT, cfg, config_error, load_config, load_config_from, read_settings

# the bundled QAuth's secrets: dummies like the two above, so Compose starts straight away
QAUTH_DUMMIES = ("QAUTH_POSTGRES_PASSWORD", "QAUTH_SECRET_KEY")


def test_the_settings_file_ships_the_bundled_qauths_dummies_that_run_sh_replaces_with_random_ones():
    settings = read_settings(REPO_ROOT / ".env.example")
    run_sh = (REPO_ROOT / "run.sh").read_text()
    for name in QAUTH_DUMMIES:
        assert f"DUMMY_{name}={settings.get(name)}\n" in run_sh, name


class TestSettingsWrittenWithTheQbasePrefix:
    """Every setting can be written QBASE_<NAME> (as QAuth's are QAUTH_<NAME>), so the `.env` of QBase can be merged with another
    product's. The plain spelling still works."""

    def test_a_prefixed_setting_is_read(self):
        assert load_config({"QBASE_SESSION_DAYS": "7"}).session_days == 7

    def test_the_prefixed_spelling_wins_when_both_are_set(self):
        assert load_config({"SESSION_DAYS": "3", "QBASE_SESSION_DAYS": "7"}).session_days == 7

    def test_an_empty_prefixed_setting_leaves_the_plain_one_alone(self):
        assert load_config({"SESSION_DAYS": "3", "QBASE_SESSION_DAYS": ""}).session_days == 3
        assert load_config({"SESSION_DAYS": "3", "QBASE_SESSION_DAYS": "  "}).session_days == 3

    def test_the_settings_that_have_no_default_can_be_prefixed_too(self):
        config = load_config_from(
            {
                "QBASE_DATABASE_URL": "postgres://u:p@localhost:5432/db",
                "QBASE_QAUTH_URL": "https://qauth.example.com",
                "QBASE_QAUTH_CLIENT_ID": "c_qbase",
                "QBASE_SECRETS_KEY": "k" * 32,
            }
        )
        assert config.qauth_client_id == "c_qbase"
        assert config.port == 3001

    def test_a_problem_names_the_setting_the_way_it_was_written(self):
        with pytest.raises(config_error(), match=r"QBASE_SESSION_DAYS must be a whole number"):
            load_config({"QBASE_SESSION_DAYS": "NaN"})
        # written plainly, it is named plainly
        with pytest.raises(config_error(), match=r"\n  - SESSION_DAYS must be a whole number"):
            load_config({"SESSION_DAYS": "NaN"})

    def test_other_variables_that_start_with_the_prefix_are_not_settings(self):
        # QBASE_VERSION, QBASE_PUBLIC_URL and QBASE_SUBNET belong to Compose, not to the server
        assert load_config({"QBASE_VERSION": "1.0.1", "QBASE_PUBLIC_URL": "http://localhost:8080", "QBASE_NOPE": "x"}).port == 3001

    def test_every_setting_the_server_reads_can_be_prefixed(self):
        source = (REPO_ROOT / "src" / "qbase" / "config.py").read_text()
        read = set(re.findall(r'(?:raw_of|integer|allow_list|key|get)\(\s*"([A-Z][A-Z0-9_]+)"', source))
        assert read, "the pattern found nothing: update this test with the way config.py reads a setting"
        assert read <= set(cfg().SETTING_NAMES), sorted(read - set(cfg().SETTING_NAMES))
        # and the list holds nothing the server does not read
        assert set(cfg().SETTING_NAMES) <= read, sorted(set(cfg().SETTING_NAMES) - read)
