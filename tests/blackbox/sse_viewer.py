"""A live share viewer for black-box tests: a thread reads GET /s/{token}/events into a buffer, so a test can ask
"did this event arrive" and "did the server end the stream" without read timeouts on the main thread.
(Not a test module; used by test_events_bridge.py and test_events_receive.py.)
"""

from __future__ import annotations

import threading
import time

import httpx


class SseViewer:
    def __init__(self, base_url: str, token: str) -> None:
        self.text = ""
        self.ended = False
        self.status: int | None = None
        self._ready = threading.Event()
        self._client = httpx.Client(base_url=base_url, timeout=httpx.Timeout(10, read=None))
        self._thread = threading.Thread(target=self._run, args=(token,), daemon=True)
        self._thread.start()
        assert self._ready.wait(10), "the live stream did not answer"
        assert self.status == 200, f"live stream answered {self.status}"

    def _run(self, token: str) -> None:
        try:
            with self._client.stream("GET", f"/s/{token}/events") as res:
                self.status = res.status_code
                self._ready.set()
                for chunk in res.iter_text():
                    self.text += chunk
        except Exception:
            pass
        finally:
            self.status = self.status or 0
            self._ready.set()
            self.ended = True

    def versions(self) -> int:
        return self.text.count("event: version")

    def wait_for(self, needle: str, seconds: float = 5.0) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if needle in self.text:
                return True
            time.sleep(0.05)
        return needle in self.text

    def wait_ended(self, seconds: float = 5.0) -> bool:
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.ended:
                return True
            time.sleep(0.05)
        return self.ended

    def close(self) -> None:
        self._client.close()
        self._thread.join(2)
