"""Compares the case count of every ported test file with the manifest (rule of 10-test-strategy: the same count, or
every difference explained). Counts `def test_` functions by AST; a parametrized case would need a manual row.

    python3 python-server/tests/_spec/check_ports.py        (no dependencies; exit 1 on a mismatch)
"""

from __future__ import annotations

import ast
import csv
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

bad = 0
done = pending = 0
for row in csv.DictReader((HERE / "manifest.csv").open()):
    if not row["python_file"]:
        pending += row["port_state"] == "pending"
        continue
    tree = ast.parse((ROOT / row["python_file"]).read_text())
    count = sum(isinstance(n, ast.FunctionDef) and n.name.startswith("test_") for n in ast.walk(tree))
    done += 1
    if count != int(row["cases"]):
        bad += 1
        print(f"MISMATCH {row['file']}: node {row['cases']} cases, python {count} ({row['python_file']})")
print(f"{done} ported files checked, {pending} still pending, {bad} mismatches")
sys.exit(1 if bad else 0)
