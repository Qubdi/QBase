"""Port of shared/__tests__/reconcile-rename-pairing.test.ts (2 cases). White-box: qbase.shared.reconcile (module not built yet).

Contract for all qbase.shared ports (tests/unit/test_schema_desc.py, test_reconcile*.py, test_drift_shared.py,
test_lint_shared.py): functions are the TypeScript names in snake_case (reconcile, diff_column, classify_change, ...);
data is plain dicts/lists with the TypeScript keys unchanged (camelCase: possibleRenames, primaryKey, ...), so the same
JSON goes in and out as in the editor. `reconcile(left, right, options=None)` returns a dict (the ChangeSet).
"""

from __future__ import annotations

from helpers import assert_scales_linearly, impl


def reconcile(left, right, options=None):
    return impl("qbase.shared.reconcile").reconcile(left, right, options)


def col(name: str, type: str = "integer") -> dict:
    return {
        "name": name, "type": type, "nullable": True, "primaryKey": False, "unique": False, "default": None,
        "length": None, "precision": None, "scale": None, "identity": False, "comment": None,
    }


def table(name: str, columns: list[dict]) -> dict:
    return {
        "key": f"public.{name}", "schema": "public", "name": name, "isView": False, "comment": None,
        "columns": columns, "indexes": [],
    }


def schema(tables: list[dict]) -> dict:
    return {"tables": tables, "relationships": []}


def old_renames(left: list[dict], right: list[dict], threshold: float) -> list[str]:
    """the earlier pairing: score every left table against every right table"""

    def sig(c):
        return f"{c['name'].lower()}:{c['type']}"

    def score(a, b):
        sa = {sig(c) for c in a["columns"]}
        sb = {sig(c) for c in b["columns"]}
        if not sa and not sb:
            return 0
        both = len(sa & sb)
        return both / (len(sa) + len(sb) - both)

    cands = []
    for d in left:
        for i in right:
            s = score(d, i)
            if s >= threshold:
                cands.append((d, i, s))
    cands.sort(key=lambda c: -c[2])  # stable, like Array.sort
    od, oi, out = set(), set(), []
    for d, i, _ in cands:
        if id(d) in od or id(i) in oi:
            continue
        od.add(id(d))
        oi.add(id(i))
        out.append(f"rename_table:{d['key']}->{i['key']}")
    return sorted(out)


class TestTableRenamePairing:
    def test_pairs_a_thousand_and_more_renamed_tables_in_well_under_a_second(self):
        n = 4000

        def mk(prefix: str, count: int = n):
            return [
                table(f"{prefix}{k}", [col("id"), col("name", "text"), col(f"f{k}_a"), col(f"f{k}_b"), col(f"f{k}_c")])
                for k in range(count)
            ]

        left, right = schema(mk("a")), schema(mk("b"))
        result = reconcile(left, right)
        assert len(result["possibleRenames"]) == n
        assert result["possibleRenames"][0]["entity"] == "table"
        # scoring every pair would take 16 times as long for 4 times the tables; pairing by a key takes about 4
        assert_scales_linearly(
            lambda size: reconcile(schema(mk("a", size)), schema(mk("b", size))), 500, 2000, slack=2.0
        )

    def test_gives_the_same_pairs_as_scoring_every_pair_on_random_small_schemas(self):
        seed = 11

        def nxt() -> int:
            nonlocal seed
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            return seed

        pool = ["id", "name", "a", "b", "c", "d", "e", "f"]

        def make(prefix: str, count: int):
            out = []
            for k in range(count):
                cols: list[str] = []  # an insertion-ordered set
                for _ in range(nxt() % 6):
                    c = pool[nxt() % len(pool)]
                    if c not in cols:
                        cols.append(c)
                out.append(table(f"{prefix}{k}", [col(c, "text" if nxt() % 5 == 0 else "integer") for c in cols]))
            return out

        for _ in range(60):
            left = make("l", 1 + nxt() % 9)
            right = make("r", 1 + nxt() % 9)
            result = reconcile(schema(left), schema(right))
            assert [r["id"] for r in result["possibleRenames"]] == old_renames(left, right, 0.6)
