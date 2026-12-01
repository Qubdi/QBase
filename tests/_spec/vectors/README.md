# Golden vectors for `qbase_shared`

One file per function of `shared/*.ts` that the server needs: `<module>.<functionName>.json`, holding
`{"module", "function", "cases": [{"args": [...], "output": ...}]}`, one case per line. `args` are the positional
arguments as JSON, `output` is what the TypeScript returned (`undefined` is `null`; an absent key is simply absent).

The inputs are built in `web/shared/__tests__/vectors-corpus.ts` from a seeded generator (random diagrams over every dialect,
mutated copies of them as "the database", names with Unicode, odd whitespace and mixed case, junk configs) plus the shop
fixture and hand-picked edge cases. All 12 lint rules and all 11 change kinds occur in them.

- `web/shared/__tests__/vectors.test.ts` regenerates every file and compares it with the one on disk, so the TypeScript cannot
  drift from the vectors and a stale file fails CI. After a deliberate change to `shared/`:
  `cd web && WRITE_VECTORS=1 npx vitest run shared/__tests__/vectors.test.ts`, then commit the files.
- `tests/unit/test_shared_vectors.py` runs each file against `qbase_shared.<module>.<snake_case function>`.

What the vectors are there to catch: `localeCompare` ordering of ids (drift items), JavaScript's `\s`, `toLowerCase`
and `toUpperCase` against Python's on non-ASCII text, `padEnd`, float scores of rename hints, JSON key order of
`reconcile` results, and `[]`/`null` for a missing value.
