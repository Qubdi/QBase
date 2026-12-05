"""Port of node-reference:server/test/typmod.test.ts (6 cases). White-box: qbase.introspect.typmod (module not built yet).

Contract chosen: `decode_typmod(type_name, typmod)` returns an object with `.precision`, a dict
{"precision": p, "scale": s} or None; `split_array_type(type_name)` returns {"base": str, "is_array": bool}.
"""

from __future__ import annotations

from helpers import assert_scales_linearly, impl


def typmod():
    return impl("qbase.introspect.typmod")


def numeric(p: int, s: int) -> int:
    """numeric(p, s) is stored as ((p << 16) | (s & 0x7ff)) + 4 (PostgreSQL 15 keeps the scale in 11 signed bits)"""
    return ((p << 16) | (s & 0x7FF)) + 4


class TestNumericTypmod:
    def test_decodes_an_ordinary_scale(self):
        d = typmod().decode_typmod
        assert d("numeric", numeric(10, 2)).precision == {"precision": 10, "scale": 2}
        assert d("numeric", numeric(5, 0)).precision == {"precision": 5, "scale": 0}
        assert d("decimal", numeric(38, 10)).precision == {"precision": 38, "scale": 10}

    def test_decodes_a_negative_scale_postgresql_15_as_negative_not_as_2046(self):
        d = typmod().decode_typmod
        assert d("numeric", numeric(5, -2)).precision == {"precision": 5, "scale": -2}
        assert d("numeric", numeric(3, -1)).precision == {"precision": 3, "scale": -1}
        assert d("numeric", numeric(1000, -1000)).precision == {"precision": 1000, "scale": -1000}

    def test_decodes_the_largest_positive_scale(self):
        assert typmod().decode_typmod("numeric", numeric(1000, 1000)).precision == {"precision": 1000, "scale": 1000}

    def test_still_reads_no_typmod_as_no_precision(self):
        assert typmod().decode_typmod("numeric", -1).precision is None


class TestSplitArrayType:
    def test_splits_one_or_several_array_suffixes_off_the_base_type(self):
        split = typmod().split_array_type
        assert split("integer") == {"base": "integer", "is_array": False}
        assert split("integer[]") == {"base": "integer", "is_array": True}
        assert split("text[][]") == {"base": "text", "is_array": True}
        assert split("[]") == {"base": "", "is_array": True}

    def test_takes_linear_time_on_a_very_long_run_of_suffixes(self):
        # the run is followed by more text, which is what made the old regex backtrack
        run = "[]" * 50_000
        assert typmod().split_array_type(f"{run}x[]") == {"base": f"{run}x", "is_array": True}
        assert_scales_linearly(lambda n: typmod().split_array_type("[]" * n + "x[]"), 5_000, 40_000)
