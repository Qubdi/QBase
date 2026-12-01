"""JSON log lines with the Node server's (pino's) field names: level as a number, time in ms, pid, hostname, then
the fields of the call and `msg`. Levels: trace 10, debug 20, info 30, warn 40, error 50, fatal 60, silent logs nothing."""

from __future__ import annotations

import json
import os
import socket
import sys
import time
from typing import Any, TextIO

LEVELS = {"trace": 10, "debug": 20, "info": 30, "warn": 40, "error": 50, "fatal": 60}

_PID = os.getpid()
_HOST = socket.gethostname()


class Logger:
    def __init__(
        self, level: str = "info", stream: TextIO | None = None, bindings: dict[str, Any] | None = None
    ) -> None:
        self.level = level
        self._threshold = LEVELS.get(level, 1000) if level != "silent" else 1000
        self.stream = stream if stream is not None else sys.stdout
        self.bindings = bindings or {}

    def child(self, **bindings: Any) -> Logger:
        return Logger(self.level, self.stream, {**self.bindings, **bindings})

    def _write(self, level: str, fields: dict[str, Any], msg: str) -> None:
        if LEVELS[level] < self._threshold:
            return
        line = {"level": LEVELS[level], "time": int(time.time() * 1000), "pid": _PID, "hostname": _HOST}
        line.update(self.bindings)
        line.update(fields)
        line["msg"] = msg
        try:
            self.stream.write(json.dumps(line, default=str) + "\n")
            self.stream.flush()
        except OSError, ValueError:
            pass  # a closed log stream must never fail a request

    def trace(self, fields: dict[str, Any] | str, msg: str = "") -> None:
        self._call("trace", fields, msg)

    def debug(self, fields: dict[str, Any] | str, msg: str = "") -> None:
        self._call("debug", fields, msg)

    def info(self, fields: dict[str, Any] | str, msg: str = "") -> None:
        self._call("info", fields, msg)

    def warn(self, fields: dict[str, Any] | str, msg: str = "") -> None:
        self._call("warn", fields, msg)

    def error(self, fields: dict[str, Any] | str, msg: str = "") -> None:
        self._call("error", fields, msg)

    def fatal(self, fields: dict[str, Any] | str, msg: str = "") -> None:
        self._call("fatal", fields, msg)

    def _call(self, level: str, fields: dict[str, Any] | str, msg: str) -> None:
        if isinstance(fields, str):
            self._write(level, {}, fields)
        else:
            self._write(level, fields, msg)
