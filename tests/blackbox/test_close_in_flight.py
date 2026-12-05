"""Port of node-reference:server/test/close-in-flight.test.ts (2 cases), black-box. Node-specific in the manifest.

Node called `app.close()` on a Fastify app inside the test. The observable behaviour is the same one a real stop has:
the server process gets SIGTERM (Docker, a process manager). Each case starts a second server process on the same
database (`start_target.extra()`), sends SIGTERM to its whole tree (it is started through a shell and tsx), and checks
what the clients see. The Python server is expected to do the same on SIGTERM (uvicorn graceful shutdown); that it
gets there by another mechanism is the owner's choice, the observable behaviour is what is pinned here.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import socket
import time

from sse_viewer import SseViewer

from helpers import Session


def descendants(pid: int) -> list[int]:
    """the process and everything it started (from /proc), the shell first"""
    found = [pid]
    for p in found:
        try:
            for task in os.listdir(f"/proc/{p}/task"):
                with open(f"/proc/{p}/task/{task}/children") as f:
                    found += [int(x) for x in f.read().split()]
        except OSError:
            pass
    return found


def sigterm(target) -> None:
    assert target.proc is not None
    for pid in descendants(target.proc.pid):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)


def test_lets_a_request_that_is_being_received_finish_instead_of_cutting_it_off(session: Session, start_target):
    body = json.dumps({"email": "nobody@example.com", "password": "whatever-it-is"}).encode()
    with start_target.extra() as t:
        host, port = t.base_url.removeprefix("http://").split(":")
        with socket.create_connection((host, int(port)), timeout=10) as sock:
            head = (
                f"POST /auth/login HTTP/1.1\r\nHost: {host}:{port}\r\ncontent-type: application/json\r\n"
                f"content-length: {len(body)}\r\nconnection: close\r\n\r\n"
            ).encode()
            sock.sendall(head + body[:10])
            time.sleep(0.1)
            # the server is told to stop while the body is still arriving
            sigterm(t)
            time.sleep(0.1)
            sock.sendall(body[10:])
            data = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                data += chunk
        status = int(data.split(b" ", 2)[1])
        assert status == 401
        # the stop really happened: the process exits after answering
        assert t.proc is not None
        t.proc.wait(timeout=15)


def test_ends_an_open_live_stream_and_finishes_closing_without_waiting_for_it(session: Session, start_target):
    owner = session.register_user("owner@example.com")
    diagram = session.create_diagram(owner)
    session.client.post(f"/diagrams/{diagram}/publish", headers=owner.headers, json={})
    made = session.client.post(
        f"/diagrams/{diagram}/share-links", headers=owner.headers, json={"live": True, "access": "anyone"}
    )
    token = made.json()["token"]
    with start_target.extra() as t:
        viewer = SseViewer(t.base_url, token)
        try:
            sigterm(t)
            assert t.proc is not None
            # a server that waited for the open stream would still be running at the deadline, which only ends the wait
            assert t.proc.wait(timeout=15) == 0
            assert viewer.wait_ended(2)
        finally:
            viewer.close()
