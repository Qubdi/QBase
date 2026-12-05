"""The golden vectors (tests/_spec/vectors) run against qbase.shared.

Each file holds the arguments and the answer of one TypeScript function over a few hundred inputs (see the README
there). The Python function is `qbase.shared.<module>.<name in snake_case>`; arguments and answers are plain JSON
values, so an optional key that is absent in TypeScript is absent in the dict.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from helpers import impl

VECTORS = Path(__file__).resolve().parent.parent / "_spec" / "vectors"
FILES = sorted(VECTORS.glob("*.json"))


def locale_compare(a: str, b: str) -> int:
    """`a.localeCompare(b)` as -1, 0 or 1, from the sort key the shared code orders by."""
    ka, kb = impl("qbase.shared.js").locale_key(a), impl("qbase.shared.js").locale_key(b)
    return 0 if ka == kb else (-1 if ka < kb else 1)


# a function the TypeScript has no name for (the collation of its sorts)
_PYTHON_NAMES = {"localeCompare": locale_compare}


def snake(name: str) -> str:
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()


@pytest.mark.parametrize("path", FILES, ids=[f.stem for f in FILES])
def test_answers_as_the_typescript_did(path: Path) -> None:
    spec = json.loads(path.read_text(encoding="utf-8"))
    fn = _PYTHON_NAMES.get(spec["function"]) or getattr(
        impl(f"qbase.shared.{spec['module'].replace('-', '_')}"), snake(spec["function"])
    )
    for index, case in enumerate(spec["cases"]):
        # a call may not change what it was given
        args = json.loads(json.dumps(case["args"]))
        before = json.loads(json.dumps(args))
        got = json.loads(json.dumps(fn(*args), ensure_ascii=False))
        assert args == before, f"case {index} of {path.name}: the call changed its input"
        assert got == case["output"], f"case {index} of {path.name}: {json.dumps(case['args'])[:300]}"
