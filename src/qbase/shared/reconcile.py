"""Port of web/shared/reconcile.ts: what has to change in a diagram for it to match the database (and the other way round).
Pure, with no dependencies, so the re-sync and the drift detection share one implementation. Data is plain dicts with
the TypeScript keys; the order of everything (changes, pairs, hints) is the TypeScript's, which the golden vectors pin."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from qbase.shared.js import locale_key, trim, utf16_key

Desc = dict[str, Any]
Change = dict[str, Any]

COLUMN_FIELDS = [
    "type",
    "nullable",
    "default",
    "primaryKey",
    "unique",
    "length",
    "precision",
    "scale",
    "identity",
    "comment",
]

# The best pairs kept for one table; a table has one rename, so a few are enough.
MAX_CANDIDATES_PER_TABLE = 10
# Right-hand tables looked at for one table, so a column every table has costs nothing.
MAX_PROBED_PER_TABLE = 5000


def _lc(s: str) -> str:
    return s.lower()


def _same_list(a: list[str], b: list[str]) -> bool:
    return len(a) == len(b) and all(x == y for x, y in zip(a, b, strict=True))


def _strictly_different(a: Any, b: Any) -> bool:
    """`a !== b` for JSON values: a number is never a boolean, and two numbers compare by value."""
    if isinstance(a, bool) or isinstance(b, bool):
        return not (isinstance(a, bool) and isinstance(b, bool) and a == b)
    return bool(a != b)


# --- tables -----------------------------------------------------------------------------------------------------


def _pair_up(
    left: list[Desc],
    right: list[Desc],
    passes: list[Callable[[Desc], str | None]],
    right_keys: list[Callable[[Desc], str]],
) -> tuple[list[tuple[Desc, Desc]], list[Desc], list[Desc]]:
    """Runs the matching passes in order of trust; each pass only sees what is left."""
    pairs: list[tuple[Desc, Desc]] = []
    lft = list(left)
    rgt = list(right)
    for left_key, right_key in zip(passes, right_keys, strict=True):
        index: dict[str, list[Desc]] = {}
        for x in rgt:
            index.setdefault(right_key(x), []).append(x)
        # a key two left items share is ambiguous from their side too
        left_counts: dict[str, int] = {}
        for x in lft:
            k = left_key(x)
            if k is not None:
                left_counts[k] = left_counts.get(k, 0) + 1
        next_left: list[Desc] = []
        taken: set[int] = set()
        for x in lft:
            k = left_key(x)
            cands = [] if k is None or left_counts[k] > 1 else [c for c in index.get(k, []) if id(c) not in taken]
            # an ambiguous name-only pass must never guess
            if len(cands) == 1:
                pairs.append((x, cands[0]))
                taken.add(id(cands[0]))
            else:
                next_left.append(x)
        lft = next_left
        rgt = [x for x in rgt if id(x) not in taken]
    return pairs, lft, rgt


def _col_signature(c: Desc) -> str:
    return f"{_lc(c['name'])}:{c['type']}"


def _similarity(a: Desc, b: Desc) -> float:
    sa = {_col_signature(c) for c in a["columns"]}
    sb = {_col_signature(c) for c in b["columns"]}
    if not sa and not sb:
        return 0
    both = sum(1 for s in sa if s in sb)
    return both / (len(sa) + len(sb) - both)


def _rename_candidates(left: list[Desc], right: list[Desc], threshold: float) -> list[dict[str, Any]]:
    """Pairs a table that exists on one side with tables on the other side whose columns are similar enough to be a
    rename, best first (ties keep left then right order). Scoring every pair is quadratic in the table count, so each
    table only meets the tables that share one of its rarest columns: a pair that reaches the threshold must share one
    of them, and the score of each such pair is the same one `_similarity` gives."""
    out: list[dict[str, Any]] = []
    if threshold <= 0:
        # every pair qualifies, even with nothing in common: keep it simple
        for d in left:
            for i in right:
                score = _similarity(d, i)
                if score >= threshold:
                    out.append({"d": d, "i": i, "score": score})
        return sorted(out, key=lambda x: x["score"], reverse=True)
    right_sigs = [{_col_signature(c) for c in t["columns"]} for t in right]
    # insertion order matters: it is the order the candidates are found in
    right_sig_lists = [list(dict.fromkeys(_col_signature(c) for c in t["columns"])) for t in right]
    holders: dict[str, list[int]] = {}
    for j, sigs in enumerate(right_sig_lists):
        for sig in sigs:
            holders.setdefault(sig, []).append(j)
    for d in left:
        mine = list(dict.fromkeys(_col_signature(c) for c in d["columns"]))
        # a pair scoring `threshold` shares at least `need` of my columns, so it shares one of the
        # (size - need + 1) rarest of them
        need = max(1, math.ceil(threshold * len(mine) - 1e-9))
        probe = len(mine) - need + 1
        if probe < 1:
            continue
        rarest = sorted(((sig, holders[sig]) for sig in mine if sig in holders), key=lambda x: len(x[1]))[:probe]
        seen: dict[int, None] = {}
        done = False
        for _sig, held in rarest:
            for j in held:
                seen[j] = None
                if len(seen) >= MAX_PROBED_PER_TABLE:
                    done = True
                    break
            if done:
                break
        mine_set = set(mine)
        scored: list[tuple[int, float]] = []
        for j in seen:
            both = sum(1 for sig in mine_set if sig in right_sigs[j])
            score = both / (len(mine_set) + len(right_sigs[j]) - both)
            if score >= threshold:
                scored.append((j, score))
        scored.sort(key=lambda x: (-x[1], x[0]))
        for j, score in scored[:MAX_CANDIDATES_PER_TABLE]:
            out.append({"d": d, "i": right[j], "score": score})
    # stable: equal scores keep the order they were found in
    return sorted(out, key=lambda x: x["score"], reverse=True)


# --- columns ----------------------------------------------------------------------------------------------------


def diff_column(d: Desc, i: Desc, ignore_comments: bool = False) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for field in COLUMN_FIELDS:
        if ignore_comments and field == "comment":
            continue
        a = d.get(field)
        b = i.get(field)
        na = trim(a) if isinstance(a, str) else a
        nb = trim(b) if isinstance(b, str) else b
        if _strictly_different(na, nb):
            out.append({"field": field, "from": a, "to": b})
    return out


# --- indexes ----------------------------------------------------------------------------------------------------


def _meaningful_indexes(t: Desc) -> list[Desc]:
    """An index that merely backs the primary key is not interesting on its own."""
    pk = sorted((c["name"] for c in t["columns"] if c["primaryKey"]), key=utf16_key)
    return [
        ix
        for ix in t["indexes"]
        if not (ix["unique"] and len(pk) > 0 and _same_list(sorted(ix["columns"], key=utf16_key), pk))
    ]


def _index_signature(ix: Desc) -> str:
    return f"{'u' if ix['unique'] else 'n'}|{','.join(_lc(c) for c in ix['columns'])}"


# --- main -------------------------------------------------------------------------------------------------------


def _diff_matched_table(
    d: Desc,
    i: Desc,
    opts: dict[str, Any],
    threshold: float,
    renames: list[Desc],
    col_maps: dict[str, dict[str, str]] | None = None,
) -> list[Change]:
    changes: list[Change] = []
    tk = d["key"]
    ignore_comments = bool(opts.get("ignoreComments"))

    if not ignore_comments and (d.get("comment") or "") != (i.get("comment") or ""):
        changes.append(
            {
                "id": f"table_comment_changed:{tk}",
                "kind": "table_comment_changed",
                "tableKey": tk,
                "from": d.get("comment"),
                "to": i.get("comment"),
            }
        )

    stored = (opts.get("sourceKeys") or {}).get("columns") or {}

    def stored_key(c: Desc) -> str | None:
        return _lc(stored[c["id"]]) if c.get("id") and stored.get(c["id"]) else None

    col_pairs, left_only, right_only = _pair_up(
        d["columns"],
        i["columns"],
        [stored_key, lambda c: _lc(c["name"])],
        [lambda c: _lc(c["name"]), lambda c: _lc(c["name"])],
    )

    name_map: dict[str, str] = {_lc(dc["name"]): ic["name"] for dc, ic in col_pairs}
    if col_maps is not None:
        col_maps[d["key"]] = name_map
    for dc, ic in col_pairs:
        diffs = diff_column(dc, ic, ignore_comments)
        if diffs:
            changes.append(
                {
                    "id": f"column_changed:{tk}.{dc['name']}",
                    "kind": "column_changed",
                    "tableKey": tk,
                    "before": dc,
                    "after": ic,
                    "changes": diffs,
                }
            )

    # a missing column and a new one of the same type may just be a rename
    used_new: set[int] = set()
    used_old: set[int] = set()
    for old in left_only:
        cands = [n for n in right_only if n["type"] == old["type"] and id(n) not in used_new]
        rivals = [o for o in left_only if o["type"] == old["type"] and id(o) not in used_old]
        if len(cands) == 1 and len(rivals) == 1:
            n = cands[0]
            used_new.add(id(n))
            used_old.add(id(old))
            follow: list[Change] = []
            diffs = [f for f in diff_column(old, n, ignore_comments) if f["field"] != "type"]
            if diffs:
                follow.append(
                    {
                        "id": f"column_changed:{tk}.{old['name']}",
                        "kind": "column_changed",
                        "tableKey": tk,
                        "before": old,
                        "after": n,
                        "changes": diffs,
                    }
                )
            renames.append(
                {
                    "id": f"rename_column:{tk}.{old['name']}->{n['name']}",
                    "entity": "column",
                    "tableKey": tk,
                    "from": old["name"],
                    "to": n["name"],
                    "score": 1,
                    "followUps": follow,
                }
            )
    for c in left_only:
        changes.append(
            {"id": f"column_removed:{tk}.{c['name']}", "kind": "column_removed", "tableKey": tk, "column": c}
        )
    for c in right_only:
        changes.append({"id": f"column_added:{tk}.{c['name']}", "kind": "column_added", "tableKey": tk, "column": c})

    # index columns are compared by their database names, so a column renamed locally does not make its indexes look
    # different
    def db_name(n: str) -> str:
        return name_map.get(_lc(n), n)

    d_idx = {_index_signature({**x, "columns": [db_name(c) for c in x["columns"]]}): x for x in _meaningful_indexes(d)}
    i_idx = {_index_signature(x): x for x in _meaningful_indexes(i)}
    for sig, ix in d_idx.items():
        if sig not in i_idx:
            changes.append(
                {"id": f"index_removed:{tk}.{ix['name']}", "kind": "index_removed", "tableKey": tk, "index": ix}
            )
    for sig, ix in i_idx.items():
        if sig not in d_idx:
            changes.append({"id": f"index_added:{tk}.{ix['name']}", "kind": "index_added", "tableKey": tk, "index": ix})
    return changes


def reconcile(diagram: Desc, database: Desc, opts: dict[str, Any] | None = None) -> dict[str, Any]:
    opts = opts or {}
    threshold = opts["renameThreshold"] if opts.get("renameThreshold") is not None else 0.6
    stored_tables = (opts.get("sourceKeys") or {}).get("tables") or {}
    changes: list[Change] = []
    renames: list[Desc] = []

    def stored_table(t: Desc) -> str | None:
        return _lc(stored_tables[t["id"]]) if t.get("id") and stored_tables.get(t["id"]) else None

    pairs, left_only, right_only = _pair_up(
        diagram["tables"],
        database["tables"],
        [
            stored_table,
            lambda t: _lc(t["key"]),
            lambda t: _lc(t["name"]),  # schema moved or unqualified: unique name only
        ],
        [lambda t: _lc(t["key"]), lambda t: _lc(t["key"]), lambda t: _lc(t["name"])],
    )

    matched: list[dict[str, Any]] = []
    d_to_db: dict[str, str] = {}
    col_maps: dict[str, dict[str, str]] = {}
    for d, i in pairs:
        entry = {"diagramKey": d["key"], "dbKey": i["key"]}
        if d.get("id") is not None:
            entry["diagramId"] = d["id"]
        matched.append(entry)
        d_to_db[d["key"]] = i["key"]
        changes.extend(_diff_matched_table(d, i, opts, threshold, renames, col_maps))

    # rename hints between tables that exist on only one side
    hinted_old: set[int] = set()
    hinted_new: set[int] = set()
    for cand in _rename_candidates(left_only, list(right_only), threshold):
        d, i, score = cand["d"], cand["i"], cand["score"]
        if id(d) in hinted_old or id(i) in hinted_new:
            continue
        hinted_old.add(id(d))
        hinted_new.add(id(i))
        renames.append(
            {
                "id": f"rename_table:{d['key']}->{i['key']}",
                "entity": "table",
                "tableKey": d["key"],
                "from": d["key"],
                "to": i["key"],
                "score": score,
                "followUps": _diff_matched_table(d, i, opts, threshold, []),
            }
        )

    for d in left_only:
        changes.append({"id": f"table_removed:{d['key']}", "kind": "table_removed", "table": d})
    for i in right_only:
        changes.append({"id": f"table_added:{i['key']}", "kind": "table_added", "table": i})

    changes.extend(_diff_relationships(diagram, database, d_to_db, col_maps))

    changes.sort(key=lambda c: locale_key(c["id"]))
    renames.sort(key=lambda r: locale_key(r["id"]))
    return {"changes": changes, "possibleRenames": renames, "matched": matched}


# --- relationships ----------------------------------------------------------------------------------------------


def _rel_signature(r: Desc) -> str:
    return f"{_lc(r['fromTable'])}|{','.join(_lc(c) for c in r['fromColumns'])}|{_lc(r['toTable'])}|{','.join(_lc(c) for c in r['toColumns'])}"


def _rel_name_key(r: Desc) -> str:
    return f"{_lc(r['fromTable'])}|{_lc(r['name'])}|{','.join(_lc(c) for c in r['fromColumns'])}"


def _diff_relationships(
    diagram: Desc, database: Desc, d_to_db: dict[str, str], col_maps: dict[str, dict[str, str]]
) -> list[Change]:
    def in_db_names(table: str, columns: list[str]) -> list[str]:
        mapping = col_maps.get(table) or {}
        return [mapping.get(_lc(c), c) for c in columns]

    # express diagram relationships in database table names
    mapped = [
        {
            "original": r,
            "translated": {
                **r,
                "fromTable": d_to_db[r["fromTable"]],
                "toTable": d_to_db[r["toTable"]],
                "fromColumns": in_db_names(r["fromTable"], r["fromColumns"]),
                "toColumns": in_db_names(r["toTable"], r["toColumns"]),
            },
        }
        for r in diagram["relationships"]
        if r["fromTable"] in d_to_db and r["toTable"] in d_to_db
    ]

    # a foreign key into a table outside the introspected set (an unselected schema, say) says nothing about the
    # diagram, so it is not reported
    known = {t["key"] for t in database["tables"]}
    db_relationships = [r for r in database["relationships"] if r["fromTable"] in known and r["toTable"] in known]

    out: list[Change] = []
    used_db: set[int] = set()
    used_diagram: set[int] = set()

    # same signature = same relationship (name differences do not matter)
    db_by_sig: dict[str, list[Desc]] = {}
    for r in db_relationships:
        db_by_sig.setdefault(_rel_signature(r), []).append(r)
    for m in mapped:
        hit = next((x for x in db_by_sig.get(_rel_signature(m["translated"]), []) if id(x) not in used_db), None)
        if hit is not None:
            used_db.add(id(hit))
            used_diagram.add(id(m["original"]))

    # same name, different columns/tables = the relationship changed
    db_by_name: dict[Any, list[Desc]] = {}
    for x in db_relationships:
        db_by_name.setdefault(_rel_name_key(x), []).append(x)
    for m in mapped:
        if id(m["original"]) in used_diagram:
            continue
        candidates = db_by_name.get(_rel_name_key(m["translated"]), [])
        # drop the ones already taken from the front, so the scan is not repeated
        while candidates and id(candidates[0]) in used_db:
            candidates.pop(0)
        hit = next((x for x in candidates if id(x) not in used_db), None)
        if hit is not None:
            used_db.add(id(hit))
            used_diagram.add(id(m["original"]))
            o = m["original"]
            out.append(
                {
                    "id": f"relationship_changed:{o['fromTable']}.{o['name']}.{','.join(o['fromColumns'])}",
                    "kind": "relationship_changed",
                    "before": o,
                    "after": hit,
                }
            )

    for m in mapped:
        if id(m["original"]) not in used_diagram:
            o = m["original"]
            out.append(
                {
                    "id": f"relationship_removed:{o['fromTable']}.{o['name']}.{','.join(o['fromColumns'])}",
                    "kind": "relationship_removed",
                    "relationship": o,
                }
            )
    for r in db_relationships:
        if id(r) not in used_db:
            out.append(
                {
                    "id": f"relationship_added:{r['fromTable']}.{r['name']}.{','.join(r['fromColumns'])}",
                    "kind": "relationship_added",
                    "relationship": r,
                }
            )
    return out
