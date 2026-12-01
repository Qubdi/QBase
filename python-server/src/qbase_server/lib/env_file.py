"""Reads settings from a `.env` file into the environment, without replacing a variable that is already set: real
environment variables win. A missing file is not an error (Docker passes everything as variables). Port of
node-reference:server/src/lib/env-file.ts (Node's `process.loadEnvFile`): `KEY=value` lines, `export` prefix, `#` comments, single,
double or backtick quotes (a double-quoted value may span lines and reads `\\n` as a newline)."""

from __future__ import annotations

import os
import re

_KEY_VALUE = re.compile(r"^\s*(?:export\s+)?([\w.-]+)\s*=\s*(.*)$")
_QUOTES = ("'", '"', "`")


def parse_env(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        match = _KEY_VALUE.match(line)
        if not match or line.lstrip().startswith("#"):
            continue
        key, rest = match.group(1), match.group(2)
        quote = rest[:1]
        if quote in _QUOTES:
            body = rest[1:]
            # a quoted value runs to its closing quote, over as many lines as it takes
            while quote not in body and i < len(lines):
                body += "\n" + lines[i]
                i += 1
            end = body.find(quote)
            value = body if end == -1 else body[:end]
            if quote == '"':
                value = value.replace("\\n", "\n")
        else:
            # an unquoted value ends at a comment
            value = rest.split("#", 1)[0].strip()
        values[key] = value
    return values


def load_env_file(path: str = ".env") -> None:
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except FileNotFoundError:
        return
    for key, value in parse_env(text).items():
        os.environ.setdefault(key, value)
