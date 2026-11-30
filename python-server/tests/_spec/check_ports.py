"""Compares the case count of every ported test file with the manifest (rule of 10-test-strategy: the same count, or
every difference explained). Counts `def test_` functions by AST, times the rows of a literal `@pytest.mark.parametrize` list.

    python3 python-server/tests/_spec/check_ports.py        (no dependencies; exit 1 on a mismatch)
"""

from __future__ import annotations

import ast
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

def _rows(fn: ast.FunctionDef) -> int:
    """1 for a plain test; the product of the rows of its literal @pytest.mark.parametrize lists otherwise."""
    n = 1
    for d in fn.decorator_list:
        if isinstance(d, ast.Call) and getattr(d.func, "attr", "") == "parametrize" and len(d.args) >= 2:
            rows = d.args[1]
            if isinstance(rows, ast.List | ast.Tuple):
                n *= len(rows.elts)
    return n


bad = 0
done = pending = 0
for row in csv.DictReader((HERE / "manifest.csv").open()):
    if not row["python_file"]:
        pending += row["port_state"] == "pending"
        continue
    count = 0
    for name in row["python_file"].split(";"):  # a Node file split over a black-box and a unit file lists both
        tree = ast.parse((ROOT / name).read_text())
        count += sum(
            _rows(n) for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
        )
    done += 1
    if count != int(row["cases"]):
        bad += 1
        print(f"MISMATCH {row['file']}: node {row['cases']} cases, python {count} ({row['python_file']})")
print(f"{done} ported files checked, {pending} still pending, {bad} mismatches")
sys.exit(1 if bad else 0)
