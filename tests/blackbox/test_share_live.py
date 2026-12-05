"""Port of node-reference:server/test/share-live.test.ts (14 cases): live share streams (GET /s/{token}/events). Black-box.

Settings: Node passed sseHeartbeatSeconds / sseMaxPerIp / sseMaxPerLink to the app; here SSE_HEARTBEAT_SECONDS,
SSE_MAX_PER_IP and SSE_MAX_PER_LINK are environment settings of the target (config markers on the cases that need them).
Node shared one app over the last `describe`; the per-test `session` fixture gives each case its own slate instead, so
every case makes its own diagram, publish and link (same assertions).
`Stream` is the port of Node's `openStream`: a reader thread feeds a queue, so `read_until` and `wait_for_end` can time out.
"""

from __future__ import annotations

import queue
import threading
import time

import httpx
import psycopg
import pytest

from helpers import Session, TestUser


class Stream:
    def __init__(self, base_url: str, path: str, headers: dict[str, str] | None = None) -> None:
        self.chunks: queue.Queue[bytes | None] = queue.Queue()
        self.buffer = ""
        self.ended = False
        self.headers: httpx.Headers | None = None
        self._status = threading.Event()
        self._network = None
        self.status = 0
        self._client = httpx.Client(base_url=base_url, timeout=httpx.Timeout(30, read=None))
        self._thread = threading.Thread(target=self._run, args=(path, headers or {}), daemon=True)
        self._thread.start()
        assert self._status.wait(10), "no answer from the stream"

    def _run(self, path: str, headers: dict[str, str]) -> None:
        try:
            with self._client.stream("GET", path, headers=headers) as res:
                self.status = res.status_code
                self.headers = res.headers
                self._network = res.extensions.get("network_stream")
                self._status.set()
                for chunk in res.iter_raw():
                    self.chunks.put(chunk)
        except Exception:  # closed by the test, or the server ended the connection
            pass
        finally:
            self._status.set()
            self.chunks.put(None)

    def read_until(self, needle: str, ms: int = 4000) -> str:
        deadline = time.monotonic() + ms / 1000
        while needle not in self.buffer:
            left = deadline - time.monotonic()
            if left <= 0 or self.ended:
                raise TimeoutError(f"timeout waiting for {needle}; got {self.buffer}" if not self.ended else f"stream ended; got {self.buffer}")
            try:
                chunk = self.chunks.get(timeout=left)
            except queue.Empty:
                raise TimeoutError(f"timeout waiting for {needle}; got {self.buffer}") from None
            if chunk is None:
                self.ended = True
                raise TimeoutError(f"stream ended; got {self.buffer}")
            self.buffer += chunk.decode(errors="replace")
        return self.buffer

    def wait_for_end(self, ms: int = 4000) -> bool:
        if self.ended:
            return True
        deadline = time.monotonic() + ms / 1000
        while time.monotonic() < deadline:
            try:
                chunk = self.chunks.get(timeout=max(deadline - time.monotonic(), 0.001))
            except queue.Empty:
                return False
            if chunk is None:
                self.ended = True
                return True
            self.buffer += chunk.decode(errors="replace")
        return False

    def close(self) -> None:
        # the reader thread sits in a blocking read: close the socket itself so the server sees the viewer leave
        try:
            if self._network is not None:
                sock = self._network.get_extra_info("socket")
                if sock is not None:
                    import socket

                    try:
                        sock.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                self._network.close()
        except Exception:
            pass
        try:
            self._client.close()
        except Exception:
            pass


class World:
    def __init__(self, s: Session, owner: TestUser) -> None:
        self.s = s
        self.owner = owner

    def diagram(self, title: str = "My diagram", publish: bool = True) -> str:
        diagram_id = self.s.create_diagram(self.owner, title)
        if publish:
            self.publish(diagram_id)
        return diagram_id

    def publish(self, diagram_id: str):
        return self.s.client.post(f"/diagrams/{diagram_id}/publish", headers=self.owner.headers, json={})

    def link(self, diagram_id: str, payload: dict) -> dict:
        res = self.s.client.post(f"/diagrams/{diagram_id}/share-links", headers=self.owner.headers, json=payload)
        assert res.status_code == 201, res.text
        return res.json()

    def open(self, token: str, headers: dict[str, str] | None = None) -> Stream:
        return Stream(self.s.base_url, f"/s/{token}/events", headers)


@pytest.fixture
def w(session: Session) -> World:
    return World(session, session.register_user("owner@example.com"))


class TestLiveShareStreamHeaders:
    def test_carries_the_same_security_headers_as_every_other_api_response(self, w: World):
        diagram_id = w.diagram()
        token = w.link(diagram_id, {"live": True})["token"]
        stream = w.open(token)
        normal = w.s.client.get(f"/s/{token}")
        stream.close()
        assert stream.status == 200
        for name in ["x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy"]:
            assert stream.headers.get(name) == normal.headers.get(name), name


@pytest.mark.config(SSE_HEARTBEAT_SECONDS="1")
class TestLiveShareStreamAndTheViewersSession:
    def setup_link(self, w: World, access: str):
        diagram_id = w.diagram()
        return w.link(diagram_id, {"live": True, "access": access})["token"]

    def test_closes_a_signed_in_viewers_stream_once_their_session_ends(self, w: World, database_url):
        token = self.setup_link(w, "signed_in")
        stream = w.open(token, {"cookie": w.owner.cookie})
        assert stream.status == 200
        stream.read_until(": connected")
        with psycopg.connect(database_url, autocommit=True) as conn:
            conn.execute("delete from sessions")
        assert stream.wait_for_end(5000) is True
        stream.close()

    def test_refuses_an_anonymous_caller_on_a_signed_in_link(self, w: World):
        token = self.setup_link(w, "signed_in")
        stream = w.open(token)
        stream.close()
        assert stream.status == 401
        assert w.s.client.get(f"/s/{token}").status_code == 401

    def test_keeps_a_stream_for_a_signed_in_viewer_whose_session_is_alive(self, w: World):
        token = self.setup_link(w, "signed_in")
        stream = w.open(token, {"cookie": w.owner.cookie})
        stream.read_until(": connected")
        stream.read_until("event: ping", 4000)
        stream.close()

    def test_does_not_tie_a_link_open_to_anyone_to_a_session(self, w: World):
        token = self.setup_link(w, "anyone")
        stream = w.open(token)
        stream.read_until(": connected")
        stream.read_until("event: ping", 4000)
        stream.close()


class TestTheHeartbeatOfALiveShareStream:
    @pytest.mark.config(SSE_HEARTBEAT_SECONDS="1")
    def test_names_the_newest_version_so_a_publish_missed_during_an_outage_still_reaches_the_viewer(
        self, w: World, database_url
    ):
        diagram_id = w.diagram()
        token = w.link(diagram_id, {"live": True})["token"]
        stream = w.open(token)
        stream.read_until("event: ping", 4000)
        with psycopg.connect(database_url, autocommit=True) as conn:
            cols = [
                r[0]
                for r in conn.execute(
                    "select column_name from information_schema.columns where table_name = 'snapshots' "
                    "and table_schema = current_schema() and column_name <> 'id' order by ordinal_position"
                ).fetchall()
            ]
            latest = conn.execute(
                "select version from snapshots where diagram_id = %s order by version desc limit 1", (diagram_id,)
            ).fetchone()[0]
            assert f'"version":{latest}' in stream.read_until(f'"version":{latest}', 4000)
            assert "event: ping" in stream.buffer
            # a version stored while no event reached this process: nothing is emitted
            select = ", ".join("version + 1" if c == "version" else f'"{c}"' for c in cols)
            conn.execute(
                f'insert into snapshots ({", ".join(chr(34) + c + chr(34) for c in cols)}) '
                f"select {select} from snapshots where diagram_id = %s and version = %s",
                (diagram_id, latest),
            )
        assert "event: ping" in stream.read_until(f'"version":{latest + 1}', 6000)
        stream.close()


class TestLiveShareViewerCapPerAddress:
    @pytest.mark.config(SSE_MAX_PER_IP="2")
    def test_stops_one_address_at_its_limit_across_links_and_frees_the_slot_on_close(self, w: World):
        tokens = []
        for n in range(3):
            diagram_id = w.diagram(f"Diagram {n}")
            tokens.append(w.link(diagram_id, {"live": True})["token"])
        a = w.open(tokens[0])
        b = w.open(tokens[1])
        a.read_until(": connected")
        b.read_until(": connected")
        # a third link, same address: refused even though that link has no viewers
        c = w.open(tokens[2])
        assert c.status == 429
        c.close()
        a.close()
        status = 429
        for _ in range(20):
            if status != 429:
                break
            time.sleep(0.1)
            d = w.open(tokens[2])
            status = d.status
            d.close()
        assert status == 200
        b.close()


class TestLiveShareViewerCap:
    @pytest.mark.config(SSE_MAX_PER_LINK="2")
    def test_refuses_viewers_past_the_per_link_limit_and_frees_the_slot_on_close(self, w: World):
        diagram_id = w.diagram()
        token = w.link(diagram_id, {"live": True})["token"]
        a = w.open(token)
        b = w.open(token)
        a.read_until(": connected")
        b.read_until(": connected")
        c = w.open(token)
        assert c.status == 429
        c.close()
        a.close()
        # the slot is released once the first viewer is gone
        status = 429
        for _ in range(20):
            if status != 429:
                break
            time.sleep(0.1)
            d = w.open(token)
            status = d.status
            d.close()
        assert status == 200
        b.close()


class TestLiveShareEventsSse:
    def test_is_unavailable_unless_the_link_has_live_enabled(self, w: World):
        diagram_id = w.diagram()
        token = w.link(diagram_id, {"live": False})["token"]
        s = w.open(token)
        assert s.status == 404
        s.close()

    def test_is_unavailable_for_bad_tokens(self, w: World):
        s = w.open("B" * 22)
        assert s.status == 404
        s.close()

    def test_sends_a_version_event_to_open_viewers_when_a_new_version_is_published(self, w: World):
        diagram_id = w.diagram()
        token = w.link(diagram_id, {"live": True})["token"]
        s = w.open(token)
        assert s.status == 200
        s.read_until(": connected")
        version = w.publish(diagram_id).json()["version"]
        text = s.read_until("event: version")
        assert f'"version":{version}' in text
        s.close()

    def test_does_not_leak_events_from_other_diagrams(self, w: World):
        diagram_id = w.diagram()
        token = w.link(diagram_id, {"live": True})["token"]
        s = w.open(token)
        s.read_until(": connected")
        w.diagram("Other")
        with pytest.raises(TimeoutError, match="timeout"):
            s.read_until("event: version", 700)
        s.close()

    def test_cuts_off_viewers_when_the_link_is_revoked(self, w: World):
        diagram_id = w.diagram()
        made = w.link(diagram_id, {"live": True})
        s = w.open(made["token"])
        s.read_until(": connected")
        w.s.client.delete(f"/diagrams/{diagram_id}/share-links/{made['id']}", headers=w.owner.headers)
        assert s.wait_for_end() is True
        s.close()

    def test_cuts_off_viewers_when_live_is_switched_off(self, w: World):
        diagram_id = w.diagram()
        made = w.link(diagram_id, {"live": True})
        s = w.open(made["token"])
        s.read_until(": connected")
        w.s.client.patch(
            f"/diagrams/{diagram_id}/share-links/{made['id']}", headers=w.owner.headers, json={"live": False}
        )
        assert s.wait_for_end() is True
        s.close()

    def test_cuts_off_viewers_on_the_old_url_when_the_token_is_regenerated(self, w: World):
        diagram_id = w.diagram()
        made = w.link(diagram_id, {"live": True})
        s = w.open(made["token"])
        s.read_until(": connected")
        w.s.client.post(f"/diagrams/{diagram_id}/share-links/{made['id']}/regenerate", headers=w.owner.headers)
        assert s.wait_for_end() is True
        s.close()
