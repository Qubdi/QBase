"""Port of node-reference:server/src/lib/sse-write.ts: constants of a live stream (Server-Sent Events) over a streaming response. The
security and CORS headers are added to a stream like to every API response, by the app's response shell."""

from collections.abc import Callable
from typing import Any

# how much unsent text a viewer's stream may hold before it is cut off
MAX_SSE_BUFFER_BYTES = 256 * 1024

# the head of an event stream beyond the common headers
EVENT_STREAM_HEADERS = {
    "cache-control": "no-cache, no-transform",
    # nginx would hold events back in a buffer until it fills
    "x-accel-buffering": "no",
}


def create_sse_writer(
    raw: Any, close: Callable[[], None], max_buffered: int = MAX_SSE_BUFFER_BYTES
) -> Callable[[str], None]:
    """A write function for one live stream. A viewer that reads slower than events arrive makes `write` buffer in memory
    without end; once more than `max_buffered` bytes wait unsent the stream is closed instead (the browser reconnects).
    `raw.write(text)` returns False when the socket's buffer is full; `raw.writable_length` is what waits unsent."""

    def send(chunk: str) -> None:
        if not raw.write(chunk) and raw.writable_length > max_buffered:
            close()

    return send
