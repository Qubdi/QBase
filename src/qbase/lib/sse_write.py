"""Port of node-reference:server/src/lib/sse-write.ts: constants of a live stream (Server-Sent Events) over a streaming response. The
security and CORS headers are added to a stream like to every API response, by the app's response shell."""

# how much unsent text a viewer's stream may hold before it is cut off
MAX_SSE_BUFFER_BYTES = 256 * 1024

# the head of an event stream beyond the common headers
EVENT_STREAM_HEADERS = {
    "cache-control": "no-cache, no-transform",
    # nginx would hold events back in a buffer until it fills
    "x-accel-buffering": "no",
}

