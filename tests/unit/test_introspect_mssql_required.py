"""Port of node-reference:server/test/introspect-mssql-required.test.ts (5 cases). The logic lives in the tests themselves (the
fixture decides when the SQL Server tests may skip), so this is a plain unit test of tests/unit/mssql_fixture.py and is green
without the Python server.
"""

from __future__ import annotations

import re

from mssql_fixture import MSSQL_SKIP_NOTICE, mssql_required


class TestWhenTheSqlServerTestsMaySkip:
    def test_skips_on_a_developer_machine_with_nothing_set(self):
        assert mssql_required({}) is False

    def test_is_required_when_asked_for(self):
        assert mssql_required({"REQUIRE_MSSQL": "1"}) is True
        assert mssql_required({"REQUIRE_MSSQL": "0"}) is False

    def test_is_required_in_ci_once_the_job_has_set_the_container_password(self):
        assert mssql_required({"CI": "true", "MSSQL_SA_PASSWORD": "x"}) is True

    def test_still_skips_in_a_ci_job_with_no_sql_server_set_up_and_the_notice_says_how_to_run_it(self):
        assert mssql_required({"CI": "true"}) is False
        assert re.search(r"docker-compose\.mssql\.yml", MSSQL_SKIP_NOTICE)
        assert re.search(r"REQUIRE_MSSQL=1", MSSQL_SKIP_NOTICE)

    def test_does_not_take_a_password_alone_outside_ci_as_a_requirement(self):
        assert mssql_required({"MSSQL_SA_PASSWORD": "x"}) is False
