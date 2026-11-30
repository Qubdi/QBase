"""Port of shared/__tests__/schema-desc.test.ts (3 cases). White-box: qbase_shared.schema_desc (module not built yet).

Contract chosen: `canonical_type(raw: str) -> str`.
"""

from __future__ import annotations

import time

from helpers import impl

ALIASES = {"int4": "integer", "int": "integer", "character varying": "varchar"}


def canonical_type(raw: str) -> str:
    return impl("qbase_shared.schema_desc").canonical_type(raw)


def regex_only(raw: str) -> tuple[str, str]:
    """the earlier implementation, kept here to prove the loop answers the same"""
    import re

    lower = re.sub(r"_", " ", re.sub(r"\s+", " ", raw.strip().lower()))
    m = re.search(r"(\[\])+$", lower)
    arrays = m.group(0) if m else ""
    return lower[: len(lower) - len(arrays)].strip(), arrays


class TestCanonicalTypeArraySuffix:
    def test_keeps_the_trailing_run_and_maps_the_base(self):
        assert canonical_type("INT4[]") == "integer[]"
        assert canonical_type("int[][]") == "integer[][]"
        assert canonical_type("character_varying[]") == "varchar[]"
        assert canonical_type("text") == "text"

    def test_answers_like_the_regex_on_random_inputs(self):
        seed = 7

        def nxt() -> int:
            nonlocal seed
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            return seed

        pieces = ["[]", "[", "]", "int4", " ", "_", "x", "INT"]
        for _ in range(500):
            s = ""
            for _ in range(nxt() % 8):
                s += pieces[nxt() % len(pieces)]
            base, arrays = regex_only(s)
            assert canonical_type(s) == f"{ALIASES.get(base, base)}{arrays}"

    def test_does_not_hang_on_a_very_long_run_of_brackets(self):
        long = "[]" * 50_000 + "x"
        start = time.perf_counter()
        canonical_type(long)
        canonical_type("[]" * 50_000)
        assert (time.perf_counter() - start) * 1000 < 100
