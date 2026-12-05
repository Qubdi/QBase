"""Port of node-reference:server/test/lock-poke.test.ts (32 cases), black-box.

Node imports diagrams/poke and maintenance and starts the app with its own settings; here everything goes over HTTP
and SQL. Case names are the Node titles in snake_case; the `describe` blocks are classes. What changed:

* The lock stream is read from a real socket (`LockStream`, a reader thread over a raw HTTP/1.1 request), the way
  Node's `openLockStream` reads a `fetch` body: a read that gave up waiting leaves the data in the buffer.
* Constants come from the source as literals: POKE_WAIT_SECONDS and POKE_COOLDOWN_SECONDS (node-reference:server/src/diagrams/poke.ts).
* SRV-045 called `settlePokesOnRelease` directly after the lock row was deleted and another tab took the diagram. Over
  HTTP the only caller is the holder's release (DELETE /lock), which deletes the lock row first and settles after, so
  the window is microseconds. The test makes it wide with a temporary trigger on lock_pokes that sleeps while a poke
  is being set to 'left', and takes the diagram for c inside it. The trigger is dropped at the end.
* 'forgets requests a day after they were made' called `purgeOldPokes`. Its only caller is the maintenance run that
  the server does once at startup (then hourly; the interval is not a setting). The test seeds the aged rows, then
  starts a server of a new settings group (SSE_HEARTBEAT_SECONDS=1801, a value nothing else uses), whose startup
  maintenance does the purge; the returned count (1) is checked as "the old row is gone, the fresh one stays".
  That start replaces the default-settings server, so the case runs after 'goes away with the diagram' (the order
  of the two is swapped).
* 'does not keep the server from shutting down' stops the target process with SIGTERM instead of `ctx.close()`.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import signal
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import uuid4

import pytest

from helpers import SAMPLE_CONTENT, Session, TestUser

POKE_WAIT_SECONDS = 60  # node-reference:server/src/diagrams/poke.ts
POKE_COOLDOWN_SECONDS = 5 * 60  # node-reference:server/src/diagrams/poke.ts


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


class LockStream:
    """A reader of one lock stream over a real socket. A reader thread keeps everything it receives in a buffer, so no
    chunk is ever lost between two calls; the waits give up after the time they are given."""

    def __init__(self, base_url: str, diagram_id: str, cookie: str | None, editor_id: str | None) -> None:
        self.cond = threading.Condition()
        self.buffer = ""
        self.done = False
        self.closed = False
        self.status = 0
        self.headers: dict[str, str] = {}
        query = "" if editor_id is None else f"?editorId={quote(editor_id, safe='')}"
        parts = urlsplit(base_url)
        self._host, self._port = parts.hostname or "127.0.0.1", parts.port or 80
        head = (
            f"GET /diagrams/{diagram_id}/lock/events{query} HTTP/1.1\r\nHost: {self._host}:{self._port}\r\n"
            "Accept: text/event-stream\r\nConnection: close\r\n"
        )
        if cookie:
            head += f"cookie: {cookie}\r\n"
        self._request = (head + "\r\n").encode()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        with self.cond:
            if not self.cond.wait_for(lambda: self.status or self.done, timeout=15):
                raise AssertionError("no answer to the lock stream request")

    def _run(self) -> None:
        import codecs

        decoder = codecs.getincrementaldecoder("utf-8")("replace")
        raw = b""
        chunked = False
        length: int | None = None
        got = 0
        in_body = False
        try:
            sock = socket.create_connection((self._host, self._port), timeout=10)
            sock.settimeout(0.1)
            sock.sendall(self._request)
            while not self.closed:
                try:
                    data = sock.recv(65536)
                except TimeoutError:
                    continue
                if not data:
                    break
                raw += data
                if not in_body:
                    end = raw.find(b"\r\n\r\n")
                    if end < 0:
                        continue
                    lines = raw[:end].decode("latin-1").split("\r\n")
                    raw = raw[end + 4 :]
                    in_body = True
                    headers = {}
                    for line in lines[1:]:
                        name, _, value = line.partition(":")
                        headers[name.strip().lower()] = value.strip()
                    chunked = "chunked" in headers.get("transfer-encoding", "").lower()
                    length = int(headers["content-length"]) if "content-length" in headers else None
                    with self.cond:
                        self.headers = headers
                        self.status = int(lines[0].split()[1])
                        self.cond.notify_all()
                body = b""
                finished = False
                if chunked:
                    while True:
                        eol = raw.find(b"\r\n")
                        if eol < 0:
                            break
                        size = int(raw[:eol].split(b";")[0] or b"0", 16)
                        if size == 0:
                            finished = True
                            break
                        if len(raw) < eol + 2 + size + 2:
                            break
                        body += raw[eol + 2 : eol + 2 + size]
                        raw = raw[eol + 2 + size + 2 :]
                else:
                    body, raw = raw, b""
                    got += len(body)
                    if length is not None and got >= length:
                        finished = True
                with self.cond:
                    self.buffer += decoder.decode(body)
                    self.done = self.done or finished
                    self.cond.notify_all()
                if finished:
                    break
            sock.close()
        except OSError:
            pass
        finally:
            with self.cond:
                self.done = True
                self.cond.notify_all()

    def json(self) -> Any:
        assert self.ended(5000), f"the answer did not end: {self.buffer!r}"
        return json.loads(self.buffer)

    def event(self, name: str, ms: int = 4000) -> dict[str, Any]:
        """the next event of this name, parsed; others stay in the buffer"""
        pattern = re.compile(rf"event: {name}\ndata: (.*)\n\n")
        deadline = time.monotonic() + ms / 1000
        with self.cond:
            while True:
                found = pattern.search(self.buffer)
                if found:
                    self.buffer = self.buffer[found.end() :]
                    return json.loads(found.group(1))
                left = deadline - time.monotonic()
                if self.done or left <= 0:
                    why = "done" if self.done else "timeout"
                    raise AssertionError(f"no {name} event ({why}); got {self.buffer!r}")
                self.cond.wait(left)

    def quiet(self, ms: int) -> bool:
        """true when no event arrives for `ms`"""
        deadline = time.monotonic() + ms / 1000
        with self.cond:
            while True:
                if "event: " in self.buffer:
                    return False
                left = deadline - time.monotonic()
                if self.done or left <= 0:
                    return True
                self.cond.wait(left)

    def text(self, needle: str, ms: int = 4000) -> str:
        deadline = time.monotonic() + ms / 1000
        with self.cond:
            while needle not in self.buffer:
                left = deadline - time.monotonic()
                if self.done or left <= 0:
                    raise AssertionError(f"no {needle}; got {self.buffer!r}")
                self.cond.wait(left)
            return self.buffer

    def ended(self, ms: int = 4000) -> bool:
        with self.cond:
            return self.cond.wait_for(lambda: self.done, timeout=ms / 1000)

    def close(self) -> None:
        self.closed = True


class Ctx:
    s: Session
    a: TestUser
    b: TestUser
    c: TestUser
    viewer: TestUser
    stranger: TestUser
    id: str
    db: Any
    open: list[LockStream]

    def lock(self, who: TestUser, editor_id: str, diagram: str | None = None):
        return self.s.client.post(
            f"/diagrams/{diagram or self.id}/lock", headers=who.headers, json={"editorId": editor_id}
        )

    def release(self, who: TestUser, editor_id: str):
        return self.s.client.delete(f"/diagrams/{self.id}/lock?editorId={editor_id}", headers=who.headers)

    def poke(self, who: TestUser | None, editor_id: str, diagram: str | None = None):
        return self.s.client.post(
            f"/diagrams/{diagram or self.id}/lock/poke",
            headers=who.headers if who else {},
            json={"editorId": editor_id},
        )

    def answer(self, who: TestUser, poke_id: str, editor_id: str, accept: Any, diagram: str | None = None):
        return self.s.client.post(
            f"/diagrams/{diagram or self.id}/lock/pokes/{poke_id}/answer",
            headers=who.headers,
            json={"editorId": editor_id, "accept": accept},
        )

    def stream(self, who: TestUser | None, editor_id: str | None, diagram: str | None = None) -> LockStream:
        st = LockStream(self.s.base_url, diagram or self.id, who.cookie if who else None, editor_id)
        self.open.append(st)
        return st

    def lock_row(self) -> dict[str, Any] | None:
        row = self.db.execute("select user_id, editor_id from diagram_locks where diagram_id = %s", (self.id,)).fetchone()
        return {"userId": str(row[0]), "editorId": row[1]} if row else None

    def poke_rows(self) -> list[dict[str, Any]]:
        rows = self.db.execute("select id, status from lock_pokes order by created_at").fetchall()
        return [{"id": str(r[0]), "status": r[1]} for r in rows]

    def save(self, who: TestUser, name: str, editor_id: str):
        current = self.s.client.get(f"/diagrams/{self.id}", headers=who.headers)
        return self.s.client.put(
            f"/diagrams/{self.id}",
            headers=who.headers,
            json={
                "content": {**SAMPLE_CONTENT, "name": name},
                "baseUpdatedAt": current.json()["updatedAt"],
                "editorId": editor_id,
            },
        )

    def poked(self) -> str:
        """a holds the lock on tab-a and b has poked it from tab-b"""
        self.lock(self.a, "tab-a")
        res = self.poke(self.b, "tab-b")
        assert res.status_code == 202
        return res.json()["pokeId"]

    def expire_lock(self) -> None:
        self.db.execute("update diagram_locks set expires_at = now() - interval '1 second' where diagram_id = %s", (self.id,))


def has(actual: dict[str, Any] | None, expected: dict[str, Any]) -> bool:
    """toMatchObject: every expected key is in the actual one (a compiled regex matches a string)"""
    if actual is None:
        return False
    for k, v in expected.items():
        if isinstance(v, re.Pattern):
            if not isinstance(actual.get(k), str) or not v.search(actual[k]):
                return False
        elif actual.get(k) != v:
            return False
    return True


HANDOFF = re.compile(r"^handoff:")


@pytest.fixture(scope="module")
def ctx(module_session: Session) -> Ctx:
    c = Ctx()
    s = c.s = module_session
    c.a = s.register_user("a@example.com")
    c.b = s.register_user("b@example.com")
    c.c = s.register_user("c@example.com")
    c.viewer = s.register_user("viewer@example.com")
    c.stranger = s.register_user("stranger@example.com")
    c.id = s.create_diagram(c.a)
    s.grant(c.b, "editor")
    s.grant(c.c, "editor")
    s.grant(c.viewer, "viewer")
    c.open = []
    return c


class TestAskingTheEditorOfALockedDiagramToStepOut:
    """describe('asking the editor of a locked diagram to step out'): one app for the file (beforeAll)"""

    @pytest.fixture(autouse=True)
    def _clean(self, ctx, db):
        ctx.db = db
        for st in ctx.open:
            st.close()
        ctx.open.clear()
        db.execute("delete from lock_pokes")
        db.execute("delete from diagram_locks")
        yield
        for st in ctx.open:
            st.close()
        ctx.open.clear()

    class TestPoking:
        """describe('poking')"""

        def test_tells_the_holder_at_once_who_is_asking_and_for_how_long_the_request_stands(self, ctx):
            ctx.lock(ctx.a, "tab-a")
            holder = ctx.stream(ctx.a, "tab-a")
            holder.text(": connected")

            res = ctx.poke(ctx.b, "tab-b")
            assert res.status_code == 202
            sent = res.json()
            assert has(sent, {"status": "sent", "holder": "a@example.com"})

            # how long is left, as seconds: a browser's clock may be off
            heard = holder.event("poke")
            assert set(heard) == {"pokeId", "from", "waitSeconds"}
            assert heard["pokeId"] == sent["pokeId"]
            assert heard["from"] == "b@example.com"
            assert isinstance(heard["waitSeconds"], (int, float)) and not isinstance(heard["waitSeconds"], bool)
            for waits in [sent["waitSeconds"], heard["waitSeconds"]]:
                assert waits > POKE_WAIT_SECONDS - 10
                assert waits <= POKE_WAIT_SECONDS

        def test_gives_the_diagram_to_the_one_who_asks_when_nobody_holds_it(self, ctx):
            res = ctx.poke(ctx.b, "tab-b")
            assert res.status_code == 200
            assert res.json() == {"status": "granted"}
            # kept for b, not for the page that asked: that one reloads, and a
            # reloaded page is a new editor
            assert has(ctx.lock_row(), {"userId": ctx.b.id, "editorId": HANDOFF})
            assert len(ctx.poke_rows()) == 0
            assert ctx.lock(ctx.c, "tab-c").json() == {"held": False, "holder": "b@example.com"}
            assert ctx.lock(ctx.b, "b-after-reload").json() == {"held": True}
            assert has(ctx.lock_row(), {"editorId": "b-after-reload"})

        def test_treats_a_lock_nobody_renewed_as_free(self, ctx):
            ctx.lock(ctx.a, "tab-a")
            ctx.expire_lock()
            assert ctx.poke(ctx.b, "tab-b").json() == {"status": "granted"}
            assert has(ctx.lock_row(), {"userId": ctx.b.id})

        def test_has_nobody_to_ask_when_the_editor_already_holds_the_lock_itself(self, ctx):
            ctx.lock(ctx.a, "tab-a")
            assert ctx.poke(ctx.a, "tab-a").json() == {"status": "granted"}
            assert len(ctx.poke_rows()) == 0
            assert has(ctx.lock_row(), {"userId": ctx.a.id})

        def test_is_only_for_people_who_can_edit(self, ctx):
            ctx.lock(ctx.a, "tab-a")
            assert ctx.poke(ctx.viewer, "tab-v").status_code == 403
            assert ctx.poke(ctx.stranger, "tab-s").status_code == 404
            assert ctx.poke(None, "x").status_code == 401
            assert len(ctx.poke_rows()) == 0

        def test_needs_an_editor_id(self, ctx):
            res = ctx.s.client.post(f"/diagrams/{ctx.id}/lock/poke", headers=ctx.b.headers, json={})
            assert res.status_code == 400

        def test_says_not_found_for_a_diagram_that_is_gone(self, ctx):
            assert ctx.poke(ctx.b, "tab-b", str(uuid4())).status_code == 404

        def test_lets_one_person_ask_once_in_five_minutes_whatever_the_answer_was(self, ctx):
            first = ctx.poked()
            assert ctx.answer(ctx.a, first, "tab-a", False).status_code == 204

            again = ctx.poke(ctx.b, "tab-b")
            assert again.status_code == 429
            assert again.json()["error"] == "poke_cooldown"
            wait = int(again.headers["retry-after"])
            assert wait > POKE_COOLDOWN_SECONDS - 10
            assert wait <= POKE_COOLDOWN_SECONDS
            assert again.json()["retryAfterSeconds"] == wait

            # somebody else may ask meanwhile: the wait is each person's own
            others = ctx.poke(ctx.c, "tab-c")
            assert others.status_code == 202
            ctx.answer(ctx.a, others.json()["pokeId"], "tab-a", False)

            # once the five minutes are over the same person may ask again
            ctx.db.execute(
                "update lock_pokes set created_at = now() - make_interval(secs => %s) where requester_id = %s",
                (POKE_COOLDOWN_SECONDS + 60, ctx.b.id),
            )
            assert ctx.poke(ctx.b, "tab-b").status_code == 202

        def test_lets_one_request_wait_at_a_time_and_not_for_ever(self, ctx):
            ctx.lock(ctx.a, "tab-a")
            first = ctx.poke(ctx.b, "tab-b").json()["pokeId"]
            second = ctx.poke(ctx.c, "tab-c")
            assert second.status_code == 409
            assert second.json()["error"] == "poke_pending"

            # nobody answered in time: the place is free again
            ctx.db.execute("update lock_pokes set expires_at = now() - interval '1 second' where id = %s", (first,))
            assert ctx.poke(ctx.c, "tab-c").status_code == 202
            rows = ctx.poke_rows()
            assert next(r for r in rows if r["id"] == first)["status"] == "expired"

    class TestAnswering:
        """describe('answering')"""

        def test_hands_the_lock_to_the_one_who_asked_when_the_holder_agrees(self, ctx):
            poke_id = ctx.poked()
            requester = ctx.stream(ctx.b, "tab-b")
            requester.text(": connected")

            assert ctx.answer(ctx.a, poke_id, "tab-a", True).status_code == 204

            assert requester.event("poke-result") == {"pokeId": poke_id, "outcome": "accepted"}
            assert has(ctx.lock_row(), {"userId": ctx.b.id, "editorId": HANDOFF})
            # the old holder is out, and nobody but b can come in
            assert ctx.save(ctx.a, "late save", "tab-a").status_code == 423
            for who, tab in [(ctx.a, "tab-a"), (ctx.c, "tab-c")]:
                assert ctx.lock(who, tab).json() == {"held": False, "holder": "b@example.com"}
            assert ctx.save(ctx.c, "by c", "tab-c").status_code == 423
            # b's page reloads (a new editor id) and claims it
            assert ctx.lock(ctx.b, "tab-b-reloaded").json() == {"held": True}
            assert ctx.save(ctx.b, "by b", "tab-b-reloaded").status_code == 200
            assert ctx.lock(ctx.c, "tab-c").json()["held"] is False

        def test_lets_the_set_aside_lock_run_out_when_its_page_never_comes(self, ctx):
            poke_id = ctx.poked()
            ctx.answer(ctx.a, poke_id, "tab-a", True)
            ctx.expire_lock()
            assert ctx.lock(ctx.c, "tab-c").json() == {"held": True}

        def test_asks_nobody_while_the_diagram_is_being_handed_to_someone_else(self, ctx):
            poke_id = ctx.poked()
            ctx.answer(ctx.a, poke_id, "tab-a", True)
            # c finds it taken by b, whose page has not claimed it yet
            res = ctx.poke(ctx.c, "tab-c")
            assert res.status_code == 409
            assert res.json()["error"] == "lock_busy"
            assert len(ctx.poke_rows()) == 1
            # for b it is theirs already
            assert ctx.poke(ctx.b, "tab-b2").json() == {"status": "granted"}

        def test_keeps_the_lock_with_the_holder_when_it_declines_and_tells_the_one_who_asked(self, ctx):
            poke_id = ctx.poked()
            requester = ctx.stream(ctx.b, "tab-b")
            requester.text(": connected")

            assert ctx.answer(ctx.a, poke_id, "tab-a", False).status_code == 204

            assert requester.event("poke-result") == {"pokeId": poke_id, "outcome": "declined"}
            assert has(ctx.lock_row(), {"userId": ctx.a.id, "editorId": "tab-a"})
            assert ctx.lock(ctx.b, "tab-b").json()["held"] is False

        def test_lets_only_the_tab_that_was_asked_answer_and_only_once(self, ctx):
            poke_id = ctx.poked()
            # the one who asked, another person, another tab of the holder, a made-up request
            assert ctx.answer(ctx.b, poke_id, "tab-b", True).status_code == 404
            assert ctx.answer(ctx.c, poke_id, "tab-a", True).status_code == 404
            assert ctx.answer(ctx.a, poke_id, "tab-2", True).status_code == 404
            assert ctx.answer(ctx.a, str(uuid4()), "tab-a", True).status_code == 404
            assert ctx.answer(ctx.a, poke_id, "tab-a", "yes").status_code == 400
            # none of that moved the lock or settled the request
            assert has(ctx.lock_row(), {"userId": ctx.a.id})
            assert ctx.poke_rows()[0]["status"] == "pending"

            assert ctx.answer(ctx.a, poke_id, "tab-a", False).status_code == 204
            twice = ctx.answer(ctx.a, poke_id, "tab-a", True)
            assert twice.status_code == 409
            assert twice.json()["error"] == "poke_answered"
            assert has(ctx.lock_row(), {"userId": ctx.a.id})

        def test_refuses_an_answer_that_came_after_the_request_stopped_waiting(self, ctx):
            poke_id = ctx.poked()
            ctx.db.execute("update lock_pokes set expires_at = now() - interval '1 second' where id = %s", (poke_id,))
            res = ctx.answer(ctx.a, poke_id, "tab-a", True)
            assert res.status_code == 410
            assert res.json()["error"] == "poke_expired"
            assert has(ctx.lock_row(), {"userId": ctx.a.id})

        def test_hands_over_nothing_when_the_holder_no_longer_has_the_lock(self, ctx):
            poke_id = ctx.poked()
            ctx.expire_lock()
            res = ctx.answer(ctx.a, poke_id, "tab-a", True)
            assert res.status_code == 409
            assert res.json()["error"] == "lock_changed"
            # and the diagram is free for whoever asks
            assert ctx.lock(ctx.b, "tab-b").json() == {"held": True}

        def test_lets_a_page_that_is_not_the_holders_release_nothing_and_tell_nobody(self, ctx):
            ctx.poked()
            ctx.release(ctx.c, "tab-a")  # right editor id, wrong user
            assert ctx.poke_rows()[0]["status"] == "pending"
            assert has(ctx.lock_row(), {"userId": ctx.a.id, "editorId": "tab-a"})

        def test_tells_the_one_waiting_when_the_holder_leaves_the_diagram_instead_of_answering(self, ctx):
            poke_id = ctx.poked()
            requester = ctx.stream(ctx.b, "tab-b")
            requester.text(": connected")

            # another tab letting go changes nothing
            ctx.release(ctx.a, "tab-2")
            assert requester.quiet(200) is True

            assert ctx.release(ctx.a, "tab-a").status_code == 204
            assert requester.event("poke-result") == {"pokeId": poke_id, "outcome": "left"}
            assert ctx.poke_rows()[0]["status"] == "left"
            # set aside for the one who waited, so nobody else slips in first
            assert has(ctx.lock_row(), {"userId": ctx.b.id, "editorId": HANDOFF})
            assert ctx.lock(ctx.c, "tab-c").json()["held"] is False
            assert ctx.lock(ctx.b, "tab-b-reloaded").json() == {"held": True}

    class TestWhenTheHolderLeavesAndSomeoneElseIsFirst:
        """describe('when the holder leaves and someone else is first')"""

        def test_srv_045_tells_the_one_who_waited_nothing_when_another_tab_already_holds_the_diagram(self, ctx, db):
            ctx.poked()
            requester = ctx.stream(ctx.b, "tab-b")
            requester.text(": connected")
            # The release deletes a's lock row and settles the pokes after; the trigger holds the settling for a
            # moment, and c takes the free diagram before the leaving is settled
            db.execute(
                "create or replace function qb_test_slow_left() returns trigger language plpgsql as "
                "$$ begin if new.status = 'left' then perform pg_sleep(1.5); end if; return new; end $$"
            )
            db.execute(
                "create trigger qb_test_slow_left before update on lock_pokes "
                "for each row execute function qb_test_slow_left()"
            )
            try:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    leaving = pool.submit(ctx.release, ctx.a, "tab-a")
                    try:
                        time.sleep(0.5)
                        assert ctx.lock(ctx.c, "tab-c").json() == {"held": True}
                    finally:
                        assert leaving.result(timeout=30).status_code == 204
            finally:
                db.execute("drop trigger if exists qb_test_slow_left on lock_pokes")
                db.execute("drop function if exists qb_test_slow_left()")

            # the diagram was not set aside for b, so b is not told it can have it
            assert requester.quiet(300) is True
            assert has(ctx.lock_row(), {"userId": ctx.c.id, "editorId": "tab-c"})

    class TestTheLockStream:
        """describe('the lock stream')"""

        def test_shows_a_request_that_was_sent_while_the_holder_was_not_connected(self, ctx):
            ctx.poked()
            poke_id = ctx.poke_rows()[0]["id"]
            holder = ctx.stream(ctx.a, "tab-a")
            heard = holder.event("poke")
            assert has(heard, {"pokeId": poke_id, "from": "b@example.com"})
            assert heard["waitSeconds"] > POKE_WAIT_SECONDS - 10

        def test_shows_the_answer_to_someone_who_was_away_when_it_came_for_a_while(self, ctx):
            poke_id = ctx.poked()
            ctx.answer(ctx.a, poke_id, "tab-a", True)

            back = ctx.stream(ctx.b, "tab-b")
            assert back.event("poke-result") == {"pokeId": poke_id, "outcome": "accepted"}

            ctx.db.execute(
                "update lock_pokes set answered_at = now() - make_interval(secs => %s) where id = %s",
                (10 * 60, poke_id),
            )
            later = ctx.stream(ctx.b, "tab-b")
            later.text(": connected")
            assert later.quiet(300) is True

        def test_does_not_show_a_waiting_request_to_a_tab_that_does_not_hold_the_lock(self, ctx):
            ctx.poked()
            other = ctx.stream(ctx.a, "tab-2")
            other.text(": connected")
            assert other.quiet(300) is True

        def test_sends_each_event_only_to_the_tab_it_is_for(self, ctx):
            ctx.lock(ctx.a, "tab-a")
            holder = ctx.stream(ctx.a, "tab-a")
            other_tab = ctx.stream(ctx.a, "tab-2")
            bystander = ctx.stream(ctx.c, "tab-c")
            requester = ctx.stream(ctx.b, "tab-b")
            for st in [holder, other_tab, bystander, requester]:
                st.text(": connected")

            poke_id = ctx.poke(ctx.b, "tab-b").json()["pokeId"]
            holder.event("poke")
            assert other_tab.quiet(300) is True
            assert bystander.quiet(100) is True
            assert requester.quiet(100) is True

            ctx.answer(ctx.a, poke_id, "tab-a", False)
            requester.event("poke-result")
            assert holder.quiet(300) is True
            assert other_tab.quiet(100) is True
            assert bystander.quiet(100) is True

        def test_is_only_for_people_who_can_edit(self, ctx):
            as_viewer = ctx.stream(ctx.viewer, "tab-v")
            assert as_viewer.status == 403
            as_stranger = ctx.stream(ctx.stranger, "tab-s")
            assert as_stranger.status == 404
            signed_out = ctx.stream(None, "x")
            assert signed_out.status == 401
            no_editor = ctx.stream(ctx.a, None)
            assert no_editor.status == 400
            gone = ctx.stream(ctx.b, "tab-b", str(uuid4()))
            assert gone.status == 404

        def test_carries_the_same_security_headers_as_every_other_api_response(self, ctx):
            st = ctx.stream(ctx.a, "tab-a")
            normal = ctx.s.client.get(f"/diagrams/{ctx.id}", headers=ctx.a.headers)
            assert st.status == 200
            assert st.headers["content-type"] == "text/event-stream"
            assert st.headers["cache-control"] == "no-cache, no-transform"
            for name in ["x-content-type-options", "x-frame-options", "referrer-policy", "content-security-policy"]:
                assert st.headers.get(name) is not None, name
                assert st.headers.get(name) == normal.headers.get(name), name

    class TestHousekeeping:
        """describe('housekeeping')"""

        def test_goes_away_with_the_diagram(self, ctx):
            other = ctx.s.create_diagram(ctx.a, "short lived")
            ctx.lock(ctx.a, "tab-a", other)
            assert ctx.poke(ctx.b, "tab-b", other).status_code == 202
            assert len(ctx.poke_rows()) == 1
            ctx.s.client.delete(f"/diagrams/{other}", headers=ctx.a.headers)
            assert len(ctx.poke_rows()) == 0

        def test_forgets_requests_a_day_after_they_were_made_and_keeps_the_recent_ones(self, ctx, start_target):
            old = ctx.poked()
            ctx.answer(ctx.a, old, "tab-a", False)
            ctx.db.execute(
                "update lock_pokes set created_at = now() - make_interval(secs => %s) where id = %s",
                (2 * 86_400, old),
            )
            fresh = ctx.poke(ctx.c, "tab-c").json()["pokeId"]

            # purgeOldPokes runs in the maintenance a server does when it starts (see the module docstring)
            with start_target(SSE_HEARTBEAT_SECONDS="1801"):
                deadline = time.monotonic() + 15
                while time.monotonic() < deadline and any(r["id"] == old for r in ctx.poke_rows()):
                    time.sleep(0.2)
                assert [r["id"] for r in ctx.poke_rows()] == [fresh]


@pytest.mark.config(SSE_HEARTBEAT_SECONDS="1", SSE_MAX_LOCK_PER_USER="2")
class TestTheLockStreamAndTheEditorsSession:
    """describe('the lock stream and the editor\\'s session'): each case had its own app, with these settings"""

    @pytest.fixture(autouse=True)
    def _streams(self):
        self.open: list[LockStream] = []
        yield
        for st in self.open:
            st.close()

    def stream(self, s: Session, who: TestUser, diagram: str, editor_id: str) -> LockStream:
        st = LockStream(s.base_url, diagram, who.cookie, editor_id)
        self.open.append(st)
        return st

    def test_closes_once_the_session_ends_and_stays_open_while_it_lasts(self, session, db):
        a = session.register_user("a@example.com")
        diagram = session.create_diagram(a)
        s = self.stream(session, a, diagram, "tab-a")
        s.text(": connected")
        s.text(": ping")
        db.execute("delete from sessions")
        assert s.ended(5000) is True

    def test_srv_042_lets_one_user_keep_only_so_many_lock_streams_open_and_frees_a_place_when_one_closes(self, session):
        a = session.register_user("a@example.com")
        b = session.register_user("b@example.com")
        diagram = session.create_diagram(a)
        session.grant(b, "editor")
        first = self.stream(session, a, diagram, "tab-1")
        second = self.stream(session, a, diagram, "tab-2")
        assert [first.status, second.status] == [200, 200]

        third = self.stream(session, a, diagram, "tab-3")
        assert third.status == 429
        assert third.json() == {"error": "too_many_streams"}

        # the limit is for each user, not for the server
        other = self.stream(session, b, diagram, "tab-b")
        assert other.status == 200

        # closing a stream gives its place back
        first.close()
        for _ in range(100):  # the place is given back when the server notices the close
            again = self.stream(session, a, diagram, "tab-4")
            if again.status == 200:
                break
            again.close()
            time.sleep(0.05)
        assert again.status == 200
        for st in [second, other, again]:
            st.close()

    def test_srv_044_hears_a_request_it_missed_on_the_next_beat_and_only_once(self, session, db):
        a = session.register_user("a@example.com")
        b = session.register_user("b@example.com")
        diagram = session.create_diagram(a)
        session.grant(b, "editor")
        session.client.post(f"/diagrams/{diagram}/lock", headers=a.headers, json={"editorId": "tab-a"})
        s = self.stream(session, a, diagram, "tab-a")
        s.text(": connected")
        # a request whose event never reached the stream (a gap in the
        # database's LISTEN connection): only the table knows about it
        row = db.execute(
            "insert into lock_pokes (diagram_id, requester_id, requester_editor_id, holder_id, holder_editor_id, "
            "expires_at) values (%s, %s, 'tab-b', %s, 'tab-a', now() + interval '60 seconds') returning id",
            (diagram, b.id, a.id),
        ).fetchone()
        assert has(s.event("poke", 5000), {"pokeId": str(row[0])})
        # the next beats (one a second) do not tell it again
        assert s.quiet(2500) is True
        s.close()

    def test_closes_when_the_editor_loses_the_right_to_edit(self, session):
        admin = session.register_user("admin@example.com")
        e = session.register_user("e@example.com")
        diagram = session.create_diagram(admin)
        session.grant(e, "editor")
        s = self.stream(session, e, diagram, "tab-e")
        s.text(": connected")
        session.grant(e, "viewer")
        assert s.ended(5000) is True


@pytest.mark.config(SSE_HEARTBEAT_SECONDS="1801")
class TestTheLockStreamAndShuttingDown:
    def test_does_not_keep_the_server_from_shutting_down(self, session, target):
        a = session.register_user("a@example.com")
        diagram = session.create_diagram(a)
        s = LockStream(session.base_url, diagram, a.cookie, "tab-a")
        try:
            s.text(": connected")
            assert target.proc is not None
            # SIGTERM to the whole process tree: the target is started through a shell and tsx
            for pid in descendants(target.proc.pid):
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGTERM)
            assert s.ended(5000) is True
            target.proc.wait(timeout=15)
        finally:
            s.close()
