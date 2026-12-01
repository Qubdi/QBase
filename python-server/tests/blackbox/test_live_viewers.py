"""Black-box half of node-reference:server/test/live-viewers.test.ts (1 of 8 cases; the 7 viewer-table cases are in
tests/unit/test_live_viewers_db.py).

"the live stream endpoint with two processes": two server processes on one database with SSE_MAX_PER_LINK=2; viewers of
both count against one cap, and a slot is freed when a viewer's connection closes.
"""

from __future__ import annotations

import contextlib
import time

import httpx
import pytest

from helpers import Session


@pytest.mark.config(SSE_MAX_PER_LINK="2")
def test_counts_viewers_of_both_against_one_cap_and_frees_the_slot_on_close(session: Session, start_target):
    s = session
    owner = s.register_user("owner@example.com")
    diagram_id = s.create_diagram(owner)
    s.client.post(f"/diagrams/{diagram_id}/publish", headers=owner.headers, json={})
    made = s.client.post(f"/diagrams/{diagram_id}/share-links", headers=owner.headers, json={"live": True})
    token = made.json()["token"]

    with start_target.extra(SSE_MAX_PER_LINK="2") as second, contextlib.ExitStack() as stack:
        base_a, base_b = s.base_url, second.base_url
        timeout = httpx.Timeout(10, read=None)

        def open_stream(base: str):
            client = stack.enter_context(httpx.Client(base_url=base, timeout=timeout))
            ctx = client.stream("GET", f"/s/{token}/events")
            res = ctx.__enter__()
            return res, ctx, client

        one, one_ctx, one_client = open_stream(base_a)
        two, _two_ctx, _ = open_stream(base_b)
        assert [one.status_code, two.status_code] == [200, 200]
        # the link holds two viewers in total, whichever process takes the third
        three, _, _ = open_stream(base_a)
        four, _, _ = open_stream(base_b)
        assert [three.status_code, four.status_code] == [429, 429]

        one_ctx.__exit__(None, None, None)
        one_client.close()
        status = 429
        for _ in range(30):
            if status != 429:
                break
            time.sleep(0.1)
            with httpx.Client(base_url=base_b, timeout=timeout) as again, again.stream("GET", f"/s/{token}/events") as res:
                status = res.status_code
        assert status == 200
