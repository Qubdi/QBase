"""The CLI half of node-reference:server/test/lint.test.ts (16 of 37 cases; the 21 HTTP cases are in tests/blackbox/test_lint.py).
White-box: qbase.cli.lint (module not built yet).

Contract chosen for the Python module:
  parse_args(argv) -> dict with the keys of Node's result, only those that were given:
      file, config, format ("text" default), failOn ("error" default), databaseType, help (False default);
      or {"error": "<message>"} with Node's messages
  run_cli(argv, io) -> exit code; `io` has read_file(path) -> str (raises when missing), out(text), err(text)
  `python -m qbase.cli.lint <args>` is the real process (exit code, stdout, stderr as Node's CLI)
Fixture: tests/_spec/fixtures/postgres-diagram.json.
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

from helpers import impl

CONTENT = json.loads((Path(__file__).resolve().parents[1] / "_spec" / "fixtures" / "postgres-diagram.json").read_text())["content"]


def cli():
    return impl("qbase.cli.lint")


def clone(x):
    return copy.deepcopy(x)


class Io:
    def __init__(self, files: dict[str, str]):
        self.files, self.o, self.e = files, "", ""

    def read_file(self, path: str) -> str:
        if path not in self.files:
            raise FileNotFoundError(f"ENOENT: {path}")
        return self.files[path]

    def out(self, text: str) -> None:
        self.o += text

    def err(self, text: str) -> None:
        self.e += text


def run(argv: list[str], files: dict[str, str] | None = None):
    io = Io(files or {})
    code = cli().run_cli(argv, io)
    return code, io.o, io.e


def clean_diagram() -> dict:
    """A diagram that has no lint errors or warnings at all."""
    d = clone(CONTENT)
    orders = next(t for t in d["tables"] if t["name"] == "orders")
    customer_id = next(f for f in orders["fields"] if f["name"] == "customer_id")
    orders["indexes"].append(
        {"id": "ix-orders-customer", "name": "idx_orders_customer_id", "unique": False, "fieldIds": [customer_id["id"]], "createdAt": 1}
    )
    return d


def with_errors() -> str:
    d = clone(CONTENT)
    for f in d["tables"][0]["fields"]:
        f["primaryKey"] = False  # a table without a primary key is an error
    return json.dumps(d)


WARNINGS_ONLY = json.dumps(CONTENT)  # one warning: FK without index
CLEAN = json.dumps(clean_diagram())


class TestArguments:
    def test_parses_files_options_and_flags(self):
        assert cli().parse_args(
            ["d.json", "--config", "c.json", "--format", "json", "--fail-on", "warning", "--database-type", "mysql"]
        ) == {"file": "d.json", "config": "c.json", "format": "json", "failOn": "warning", "databaseType": "mysql", "help": False}
        assert cli().parse_args([]) == {"format": "text", "failOn": "error", "help": False}
        assert cli().parse_args(["-h"])["help"] is True

    def test_rejects_bad_input(self):
        assert cli().parse_args(["--format", "xml"]) == {"error": "--format must be text or json"}
        assert "error" in cli().parse_args(["--fail-on", "loud"])
        assert cli().parse_args(["--config"]) == {"error": "--config needs a value"}
        assert cli().parse_args(["--nope"]) == {"error": "unknown option --nope"}
        assert cli().parse_args(["a.json", "b.json"]) == {"error": "only one diagram file is accepted"}


class TestExitCodes:
    def test_exits_0_and_says_so_when_nothing_is_wrong(self):
        code, out, _ = run(["d.json"], {"d.json": CLEAN})
        assert code == 0
        assert out == "No problems found.\n"

    def test_exits_1_when_there_are_errors(self):
        import re

        code, out, _ = run(["d.json"], {"d.json": with_errors()})
        assert code == 1
        assert re.search(r"ERROR\s+table-without-primary-key", out)
        assert re.search(r"\d+ problem\(s\): [1-9]\d* error", out)

    def test_does_not_fail_on_warnings_by_default_but_does_with_fail_on_warning(self):
        assert run(["d.json"], {"d.json": WARNINGS_ONLY})[0] == 0
        assert run(["d.json", "--fail-on", "warning"], {"d.json": WARNINGS_ONLY})[0] == 1
        assert run(["d.json", "--fail-on", "info"], {"d.json": WARNINGS_ONLY})[0] == 1

    def test_never_fails_with_fail_on_never(self):
        assert run(["d.json", "--fail-on", "never"], {"d.json": with_errors()})[0] == 0

    def test_exits_2_for_usage_and_input_problems_writing_to_stderr(self):
        for argv, files in [
            ([], {}),
            (["--nope"], {}),
            (["missing.json"], {}),
            (["d.json"], {"d.json": "not json"}),
            (["d.json"], {"d.json": '{"hello":1}'}),
            (["d.json", "--config", "c.json"], {"d.json": CLEAN, "c.json": "{"}),
        ]:
            code, _, err = run(argv, files)
            assert code == 2, json.dumps(argv)
            assert len(err) > 0

    def test_prints_help_and_exits_0(self):
        code, out, _ = run(["--help"])
        assert code == 0
        assert "Usage: lint" in out


class TestInputAndOutput:
    def test_accepts_the_server_wrapper_as_well_as_a_plain_export(self):
        wrapped = json.dumps({"title": "x", "content": json.loads(with_errors())})
        assert run(["d.json"], {"d.json": wrapped})[0] == 1

    def test_applies_a_config_file(self):
        cfg = json.dumps({"rules": {"table-without-primary-key": {"enabled": False}}})
        assert run(["d.json", "--config", "c.json"], {"d.json": with_errors(), "c.json": cfg})[0] == 0

    def test_can_raise_a_rule_to_an_error(self):
        cfg = json.dumps({"rules": {"foreign-key-without-index": {"severity": "error"}}})
        assert run(["d.json", "--config", "c.json"], {"d.json": WARNINGS_ONLY, "c.json": cfg})[0] == 1

    def test_prints_json_that_ci_can_parse(self):
        code, out, _ = run(["d.json", "--format", "json"], {"d.json": with_errors()})
        parsed = json.loads(out)
        assert parsed["summary"]["error"] > 0
        assert "ruleId" in parsed["findings"][0]
        assert code == 1

    def test_lets_the_database_type_be_overridden(self):
        d = clone(CONTENT)
        email = next(f for f in d["tables"][0]["fields"] if f["name"] == "email")
        del email["characterMaximumLength"]
        files = {"d.json": json.dumps({**d, "databaseType": "postgresql"})}

        def bare_varchar(*extra: str) -> list:
            _, out, _ = run(["d.json", "--format", "json", *extra], files)
            return [f for f in json.loads(out)["findings"] if f["ruleId"] == "varchar-without-length"]

        # PostgreSQL allows a bare varchar; the override makes it a finding
        assert bare_varchar() == []
        assert len(bare_varchar("--database-type", "sql_server")) == 1


class TestAsARealProcess:
    def spawn(self, tmp_path: Path, *args: str):
        cli()  # a missing module must fail here, not pass as an exit code
        return subprocess.run(
            [sys.executable, "-m", "qbase.cli.lint", *args], capture_output=True, text=True, timeout=60
        )

    def test_exits_non_zero_when_errors_exist(self, tmp_path):
        p = tmp_path / "bad.json"
        p.write_text(with_errors())
        r = self.spawn(tmp_path, str(p))
        assert r.returncode == 1
        assert "table-without-primary-key" in r.stdout

    def test_exits_zero_when_the_diagram_is_clean(self, tmp_path):
        p = tmp_path / "ok.json"
        p.write_text(CLEAN)
        r = self.spawn(tmp_path, str(p))
        assert r.returncode == 0
        assert "No problems found." in r.stdout

    def test_exits_2_for_a_missing_file(self, tmp_path):
        r = self.spawn(tmp_path, str(tmp_path / "nope.json"))
        assert r.returncode == 2
        assert "cannot read input" in r.stderr
