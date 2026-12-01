"""Port of node-reference:server/test/sse-write.test.ts (3 cases). White-box: qbase_server.lib.sse_write (module not built yet).

Contract chosen: create_sse_writer(raw, close, max_buffered=...) -> send(text). `raw` has write(text) -> bool (False when
the socket's buffer is full) and a `writable_length` attribute (bytes waiting unsent). The stream is closed (close() once)
only when a write was not accepted AND more than max_buffered bytes wait.
"""

from __future__ import annotations

from helpers import impl


class Stream:
    def __init__(self, accepts: bool, buffered: int) -> None:
        self.accepts = accepts
        self.writable_length = buffered
        self.written: list[str] = []

    def write(self, text: str) -> bool:
        self.written.append(text)
        return self.accepts


class Close:
    def __init__(self) -> None:
        self.calls = 0

    def __call__(self) -> None:
        self.calls += 1


class TestCreateSseWriter:
    def test_writes_and_keeps_the_stream_open_while_the_viewer_keeps_up(self):
        raw, close = Stream(True, 0), Close()
        impl("qbase_server.lib.sse_write").create_sse_writer(raw, close)("hello")
        assert raw.written == ["hello"]
        assert close.calls == 0

    def test_tolerates_a_short_backlog_as_when_the_socket_is_briefly_busy(self):
        close = Close()
        impl("qbase_server.lib.sse_write").create_sse_writer(Stream(False, 1_000), close, 10_000)("x")
        assert close.calls == 0

    def test_closes_the_stream_when_too_much_is_waiting_unsent(self):
        close = Close()
        impl("qbase_server.lib.sse_write").create_sse_writer(Stream(False, 20_000), close, 10_000)("x")
        assert close.calls == 1
