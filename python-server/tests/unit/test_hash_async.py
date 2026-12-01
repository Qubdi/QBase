"""Port of node-reference:server/test/hash-async.test.ts (4 cases). White-box: qbase_server.lib.hash (module not built yet).

Contract chosen for the Python module: `diagram_hash_async(title, content)` is a coroutine returning the same hex
string as `diagram_hash`. The Node event-loop case (monitorEventLoopDelay, max delay < 150 ms) becomes an asyncio
one: a ticker task sleeps 2 ms in a loop while a large diagram is hashed; the longest gap between ticks must stay
under 150 ms, which a single synchronous pass over a large diagram would not.
"""

from __future__ import annotations

import asyncio
import time

from helpers import impl


def h():
    return impl("qbase_server.lib.hash")


def diagram(tables: int) -> dict:
    return {
        "id": "d",
        "name": "n",
        "updatedAt": "ignored",
        "tables": [
            {
                "name": f"t{i}",
                "id": f"id{i}",
                "fields": [
                    {
                        "primaryKey": k == 0,
                        "name": f"c{k}",
                        "nullable": True,
                        "type": {"name": "integer", "id": "integer"},
                    }
                    for k in range(12)
                ],
            }
            for i in range(tables)
        ],
        "relationships": [],
    }


class TestDiagramHashAsync:
    def test_gives_the_hash_diagram_hash_gives(self):
        d = diagram(50)
        assert asyncio.run(h().diagram_hash_async("title", d)) == h().diagram_hash("title", d)

    def test_agrees_on_odd_shapes(self):
        shapes = [
            {},
            [],
            None,
            {"b": None, "c": [None, 1, "x", [], {}]},
            {"z": 1, "a": {"y": [1, [2, [3, {"p": 'é"\\n'}]]], "b": 2}},
            {"tables": [[], [[]], {"x": {"y": {"z": {"w": 1}}}}]},
            [1, 2, 3],
            "text",
        ]
        for shape in shapes:
            assert asyncio.run(h().diagram_hash_async("t", shape)) == h().diagram_hash("t", shape)

    def test_does_not_depend_on_key_order_and_ignores_the_top_level_updated_at(self):
        a = {"x": 1, "y": {"b": 1, "a": 2}, "updatedAt": "1"}
        b = {"y": {"a": 2, "b": 1}, "x": 1, "updatedAt": "2"}
        assert asyncio.run(h().diagram_hash_async("t", a)) == asyncio.run(h().diagram_hash_async("t", b))

    def test_lets_the_event_loop_run_while_it_hashes_a_large_diagram(self):
        d = diagram(30_000)

        async def run():
            gaps: list[float] = []
            stop = asyncio.Event()

            async def ticker():
                last = time.perf_counter()
                while not stop.is_set():
                    await asyncio.sleep(0.002)
                    now = time.perf_counter()
                    gaps.append(now - last)
                    last = now

            task = asyncio.create_task(ticker())
            await asyncio.sleep(0.01)
            digest = await h().diagram_hash_async("title", d)
            stop.set()
            await task
            return digest, max(gaps)

        digest, longest = asyncio.run(run())
        assert digest == h().diagram_hash("title", d)
        # one pass in a single go holds the loop for the whole hash
        assert longest < 0.150
