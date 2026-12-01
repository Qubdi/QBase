"""Port of node-reference:server/test/env-file.test.ts (3 cases). White-box: qbase_server.lib.env_file (module not built yet).

load_env_file(path) puts KEY=value lines into os.environ without replacing a variable that is already set.
"""

from __future__ import annotations

import os

import pytest

from helpers import impl


def load(path):
    return impl("qbase_server.lib.env_file").load_env_file(path)


@pytest.fixture(autouse=True)
def clean_env():
    yield
    os.environ.pop("QB_TEST_FROM_FILE", None)
    os.environ.pop("QB_TEST_ALREADY_SET", None)


class TestLoadEnvFile:
    def test_puts_the_settings_of_the_file_into_the_environment(self, tmp_path):
        file = tmp_path / "a.env"
        file.write_text("QB_TEST_FROM_FILE=hello\n")
        load(str(file))
        assert os.environ["QB_TEST_FROM_FILE"] == "hello"

    def test_does_not_replace_a_variable_that_is_already_set(self, tmp_path):
        file = tmp_path / "b.env"
        file.write_text("QB_TEST_ALREADY_SET=from-file\n")
        os.environ["QB_TEST_ALREADY_SET"] = "from-environment"
        load(str(file))
        assert os.environ["QB_TEST_ALREADY_SET"] == "from-environment"

    def test_is_fine_with_no_file_at_all(self, tmp_path):
        load(str(tmp_path / "missing.env"))  # must not raise
