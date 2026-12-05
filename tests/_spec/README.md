# Spec v2: the Node test suite the Python server is built against

`manifest.csv` has one row per Node test file of **spec v2**, which is `main` plus `integration/qauth`, converted
to QAuth-only (sign-in only through QAuth; local passwords, two-factor, sign-up and the setup token removed).
Taken at the commit that adds this file; the Node server suite was green there on a throwaway PostgreSQL 18.

| | Files | Cases |
| --- | --- | --- |
| `node-reference:server/test/` | 112 (111 passed, 1 skipped) | 1,312 (1,295 passed, 17 skipped) |
| `web/shared/__tests__/` | 6 | 121 |
| Spec v2 total, ported or approved-out | 117 files to port + 1 shared file removed | 1,433 (the 26 cases of `shared/password` count here) |
| Removed with the local sign-in (rows with fate `removed`) | 13 server files | about 130 (counted from `main` with a regex) |

Columns: `file, area, fate (kept|rewritten|removed|node-specific), kind (blackbox|whitebox|migration), needs (pg|mssql|none),
config_overrides (the test starts the app with its own settings), cases, passed, skipped, port_order (batch letter of
13-test-port-batches), status, server_internals_imported, reason, python_file, port_state` (`port_state`: green-on-node, xfail-until-module, pending, not-ported).
`cases` is the count of the original Node file at port time; the Python files have grown since, so the counts are a record, not a check.

- `kind` is `blackbox` only when the file uses `createTestApp` and imports nothing but `db/schema`; anything that imports
  other server modules (`server_internals_imported`) is `whitebox`, because those parts cannot run over HTTP.
- `config_overrides=yes` files need the target restarted per settings group (12-test-harness).
- **17 skipped cases** are all in `introspect-sqlserver`: they need the SQL Server container
  (`deploy/docker-compose.mssql.yml`). They are not spec until they have run green against it.
- `cases` counts what vitest ran, so `it.each` rows are counted one by one.

## Needs the owner's decision

1. `removed` files (13 server files and `shared/password.test.ts`): each reason is in the manifest.
2. `node-specific` candidates: `db-client`, `close-in-flight`, `server-wiring`, `shutdown`. Each needs an observable
   Python equivalent or an approved exclusion.
3. `hash-async` stays, but its event-loop case needs an observable equivalent.
4. Corrections to the plan's guesses: `hash` and `hash-async` test the diagram content hash, not passwords, so they
   are kept (batch F); `typmod`, `nul-text-unit`, `postgres-ssl` and `startup` are plain logic and stay.
