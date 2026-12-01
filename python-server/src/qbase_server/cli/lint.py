"""QBase schema lint for CI (port of node-reference:server/src/cli/lint.ts):
    python -m qbase_server.cli.lint diagram.json [--config lint.json] [--format text|json]
                                    [--fail-on error|warning|info|never] [--database-type postgresql]
Exit codes: 0 = nothing at or above --fail-on, 1 = findings, 2 = bad usage or unreadable input."""

from __future__ import annotations

import json
import sys
from typing import Any, Protocol

from qbase_shared.lint import exceeds, format_finding, lint, normalize_config, summarize_findings

USAGE = """Usage: lint <diagram.json> [options]

  --config <file>         lint settings (rules, severities, naming) as JSON
  --format text|json      output format (default text)
  --fail-on <level>       error | warning | info | never (default error)
  --database-type <type>  override the diagram's database type
"""


class CliIo(Protocol):
    def read_file(self, path: str) -> str: ...
    def out(self, text: str) -> None: ...
    def err(self, text: str) -> None: ...


class _UsageError(Exception):
    pass


def parse_args(argv: list[str]) -> dict[str, Any]:
    args: dict[str, Any] = {"format": "text", "failOn": "error", "help": False}
    i = 0
    while i < len(argv):
        a = argv[i]

        def value(flag: str = a) -> str:
            nonlocal i
            i += 1
            if i >= len(argv):
                raise _UsageError(f"{flag} needs a value")
            return argv[i]

        try:
            if a in ("--help", "-h"):
                args["help"] = True
            elif a == "--config":
                args["config"] = value()
            elif a == "--format":
                v = value()
                if v not in ("text", "json"):
                    raise _UsageError("--format must be text or json")
                args["format"] = v
            elif a == "--fail-on":
                v = value()
                if v not in ("error", "warning", "info", "never"):
                    raise _UsageError("--fail-on must be error, warning, info or never")
                args["failOn"] = v
            elif a == "--database-type":
                args["databaseType"] = value()
            elif a.startswith("-"):
                raise _UsageError(f"unknown option {a}")
            elif "file" not in args:
                args["file"] = a
            else:
                raise _UsageError("only one diagram file is accepted")
        except _UsageError as e:
            return {"error": str(e)}
        i += 1
    return args


def _is_object(v: Any) -> bool:
    return isinstance(v, dict)


def _check_shape(diagram: dict[str, Any]) -> None:
    """Raises, naming the table, when the lint would hit a table or column shape it cannot read."""
    for i, t in enumerate(diagram["tables"]):
        if not _is_object(t):
            raise ValueError(f"tables[{i}] is not an object")
        where = f'table "{t["name"]}"' if isinstance(t.get("name"), str) else f"table #{i}"
        if not isinstance(t.get("fields"), list):
            raise ValueError(f'{where} has no "fields" array')
        for j, f in enumerate(t["fields"]):
            if not _is_object(f) or not _is_object(f.get("type")):
                raise ValueError(f'{where}: fields[{j}] needs an object "type"')
            if not isinstance(f.get("name"), str):
                raise ValueError(f'{where}: fields[{j}] needs a text "name"')
        if "indexes" in t and t["indexes"] is not None and not isinstance(t["indexes"], list):
            raise ValueError(f'{where}: "indexes" is not an array')
        for j, x in enumerate(t.get("indexes") or []):
            if not _is_object(x) or not isinstance(x.get("fieldIds"), list):
                raise ValueError(f'{where}: indexes[{j}] needs a "fieldIds" array')
    if (
        "relationships" in diagram
        and diagram["relationships"] is not None
        and not isinstance(diagram["relationships"], list)
    ):
        raise ValueError('"relationships" is not an array')


def _diagram_of(data: Any) -> dict[str, Any]:
    """A QBase export, or the server's { title, content } wrapper."""
    if _is_object(data):
        diagram = None
        if isinstance(data.get("tables"), list):
            diagram = data
        elif _is_object(data.get("content")) and isinstance(data["content"].get("tables"), list):
            diagram = data["content"]
        if diagram is not None:
            _check_shape(diagram)
            return dict(diagram)
    raise ValueError('the file does not look like a QBase diagram (no "tables")')


def run_cli(argv: list[str], io: CliIo) -> int:
    args = parse_args(argv)
    if "error" in args:
        io.err(f"{args['error']}\n{USAGE}")
        return 2
    if args["help"]:
        io.out(USAGE)
        return 0
    if "file" not in args:
        io.err(f"missing diagram file\n{USAGE}")
        return 2

    config: Any = {}
    try:
        diagram = _diagram_of(json.loads(io.read_file(args["file"])))
        if "config" in args:
            config = normalize_config(json.loads(io.read_file(args["config"])))
    except Exception as e:
        io.err(f"cannot read input: {e}\n")
        return 2
    if "databaseType" in args:
        diagram = {**diagram, "databaseType": args["databaseType"]}

    try:
        findings = lint(diagram, config)
    except Exception as e:
        # exit 1 means "findings"; a diagram the linter cannot read is an input fault
        io.err(f"cannot lint this diagram: {e}\n")
        return 2
    summary = summarize_findings(findings)
    if args["format"] == "json":
        io.out(json.dumps({"findings": findings, "summary": summary}, indent=2, ensure_ascii=False) + "\n")
    elif not findings:
        io.out("No problems found.\n")
    else:
        io.out(
            "\n".join(format_finding(f) for f in findings)
            + f"\n\n{summary['total']} problem(s): {summary['error']} error, {summary['warning']} warning, {summary['info']} info\n"
        )
    return 1 if args["failOn"] != "never" and exceeds(findings, args["failOn"]) else 0


class _StdIo:
    def read_file(self, path: str) -> str:
        with open(path, encoding="utf-8") as f:
            return f.read()

    def out(self, text: str) -> None:
        sys.stdout.write(text)

    def err(self, text: str) -> None:
        sys.stderr.write(text)


def main() -> int:
    return run_cli(sys.argv[1:], _StdIo())


if __name__ == "__main__":
    sys.exit(main())
