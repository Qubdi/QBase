"""The two things the 500-viewer load test found in the Python server (see docs: step 4.1).

1. A container starts with a soft limit of 1,024 open files; Node raises it to the hard limit by itself, the Python
   server must too, or a few hundred live streams make `accept` fail with "Too many open files".
2. That failure is reported by the event loop, not raised in a task: it must be logged and survived, not treated as an
   unhandled rejection that shuts the server down.
"""

from __future__ import annotations

import asyncio
import resource

from qbase_server import server


def test_raises_the_soft_limit_of_open_files_to_the_hard_limit(monkeypatch):
    seen: list[tuple[int, int]] = []
    monkeypatch.setattr(resource, "getrlimit", lambda _r: (1024, 524288))
    monkeypatch.setattr(resource, "setrlimit", lambda _r, limits: seen.append(limits))
    assert server.raise_file_limit() == 524288
    assert seen == [(524288, 524288)]


def test_an_unlimited_hard_limit_is_raised_to_a_large_number(monkeypatch):
    seen: list[tuple[int, int]] = []
    monkeypatch.setattr(resource, "getrlimit", lambda _r: (1024, resource.RLIM_INFINITY))
    monkeypatch.setattr(resource, "setrlimit", lambda _r, limits: seen.append(limits))
    assert server.raise_file_limit() == 1_048_576
    assert seen == [(1_048_576, resource.RLIM_INFINITY)]


def test_a_limit_that_cannot_be_changed_is_left_alone(monkeypatch):
    monkeypatch.setattr(resource, "getrlimit", lambda _r: (1024, 524288))

    def refuse(_r, _limits):
        raise ValueError("not allowed")

    monkeypatch.setattr(resource, "setrlimit", refuse)
    assert server.raise_file_limit() == -1


def test_an_error_nobody_awaited_is_an_unhandled_rejection_and_closes_the_server():
    reported: list[tuple[str, BaseException]] = []
    spawned: list = []

    async def on_error(kind, exc):
        reported.append((kind, exc))

    handler = server.loop_error_handler(on_error, spawned.append)
    boom = RuntimeError("nobody awaited this")
    handler(asyncio.new_event_loop(), {"message": "Task exception was never retrieved", "exception": boom, "task": object()})
    assert len(spawned) == 1
    asyncio.run(spawned[0])
    assert reported == [("unhandled rejection", boom)]


def test_a_failed_accept_is_logged_by_the_loop_and_the_server_keeps_running():
    spawned: list = []
    handled: list[dict] = []
    loop = asyncio.new_event_loop()
    loop.default_exception_handler = handled.append  # type: ignore[method-assign]

    async def on_error(kind, exc):  # pragma: no cover - must not be called
        raise AssertionError("an accept error is not a crash")

    handler = server.loop_error_handler(on_error, spawned.append)
    ctx = {"message": "socket.accept() out of system resource", "exception": OSError(24, "Too many open files")}
    handler(loop, ctx)
    assert spawned == []
    assert handled == [ctx]
