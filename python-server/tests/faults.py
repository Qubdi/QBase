"""A TCP proxy in front of PostgreSQL that can go wrong on purpose.

Node's tests give the app a stub database that fails or hangs. A black-box test cannot, so the target's
DATABASE_URL points here and the test flips the mode while the target runs:

  ok      pass bytes both ways
  refuse  close every connection at once and every new one on arrival (a database that is down)
  hang    accept connections and never answer (a database that has hung)

Changing the mode drops the connections already open, so the target's pool has to meet the new state.
"""

from __future__ import annotations

import socket
import threading
from contextlib import suppress


class FaultProxy:
    def __init__(self, upstream_host: str, upstream_port: int) -> None:
        self._upstream = (upstream_host, upstream_port)
        self._mode = "ok"
        self._lock = threading.Lock()
        self._open: list[socket.socket] = []
        self._stop = threading.Event()
        self._listener = socket.socket()
        self._listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(64)
        self._listener.settimeout(0.2)
        self.port: int = self._listener.getsockname()[1]
        self._thread = threading.Thread(target=self._accept, daemon=True)
        self._thread.start()

    # -- control ---------------------------------------------------------------------------------------------
    @property
    def mode(self) -> str:
        return self._mode

    def set_mode(self, mode: str) -> None:
        assert mode in ("ok", "refuse", "hang")
        with self._lock:
            self._mode = mode
            dropped, self._open = self._open, []
        for s in dropped:
            self._close(s)

    def close(self) -> None:
        self._stop.set()
        self._thread.join(timeout=2)
        self.set_mode("refuse")
        self._listener.close()

    # -- plumbing --------------------------------------------------------------------------------------------
    @staticmethod
    def _close(s: socket.socket) -> None:
        with suppress(OSError):
            s.shutdown(socket.SHUT_RDWR)
        with suppress(OSError):
            s.close()

    def _accept(self) -> None:
        while not self._stop.is_set():
            try:
                client, _ = self._listener.accept()
            except (TimeoutError, OSError):
                continue
            with self._lock:
                mode = self._mode
                if mode != "refuse":
                    self._open.append(client)
            if mode == "refuse":
                self._close(client)
            elif mode == "ok":
                threading.Thread(target=self._pipe, args=(client,), daemon=True).start()
            # hang: keep the socket open and say nothing

    def _pipe(self, client: socket.socket) -> None:
        try:
            upstream = socket.create_connection(self._upstream, timeout=5)
        except OSError:
            self._close(client)
            return
        upstream.settimeout(None)
        with self._lock:
            self._open.append(upstream)

        def pump(src: socket.socket, dst: socket.socket) -> None:
            try:
                while data := src.recv(65536):
                    dst.sendall(data)
            except OSError:
                pass
            finally:
                self._close(src)
                self._close(dst)

        threading.Thread(target=pump, args=(upstream, client), daemon=True).start()
        pump(client, upstream)
