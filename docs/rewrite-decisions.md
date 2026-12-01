# Python rewrite: decision log

Status of the questions in the plan's `16-decisions.md`. **Open** means the owner has not decided; each has a recommendation and the evidence behind it. **Settled** items say by whom and when. Nothing marked *proposed* is binding until an owner line is filled in.

Facts checked on 2026-11-30: Docker 29.9.3 is available; the host has Python 3.14.8, no `uv`, no `pip3`; the Node server introspects only PostgreSQL (`pg`) and SQL Server (`mssql`); the editor-serving build mounts the API at `/api`, the standalone API has no prefix.

## Needed before step 1

### 1. Python version: proposed 3.13
- Run on `python:3.13-slim` (Debian) in Docker; pin `.python-version` to 3.13 and `requires-python = ">=3.13,<3.14"`.
- The host has 3.14, which is newer than the image. Develop on 3.13 (through `uv`) so what runs here is what ships.
- Check at step 1: wheels exist for `psycopg`, `pyodbc`, `cryptography` and `httpx` on 3.13 (all have them as of now; confirm with the first `uv sync`).
- Owner: _undecided_

### 2. SQL Server driver: `pyodbc` with Microsoft's ODBC driver 18. DECIDED by the owner, 2026-12-01
- Done: `introspect/sqlserver.py`; the 17 `introspect-sqlserver` cases run green against SQL Server 2025, with the 37 unit, 2 redirect and 5 connection-lost cases. The image carries `msodbcsql18` (version pinned, key fingerprint checked) and `libgssapi-krb5-2`.
- The driver opens its own socket, so the wire goes through the one-shot loopback relay PostgreSQL uses. The relay dials only the vetted address, counts bytes, and reads the login answer while it is in the clear to refuse a routing redirect. **Known weaker point:** with TLS the login answer is encrypted and cannot be read, so a redirect is noticed only after the driver has followed it (the connection is then refused, but the other address may have been dialled). Node's tedious connector never dialled it. Keep egress filtered if that matters.
(proposal text kept below)
- The Node server only uses SQL Server for introspection (`introspect/sqlserver.ts`), read only, with `encrypt` and `trustServerCertificate` options. ODBC Driver 18 covers both and is Microsoft's supported path. `pymssql` (FreeTDS) avoids installing a Microsoft package but handles TLS options less completely.
- Cost: the image needs the Microsoft apt repository and its licence acceptance (`ACCEPT_EULA=Y`); `pyodbc` is blocking, so calls run in a thread pool.
- Decide by evidence: the 17 `introspect-sqlserver` cases are skipped on Node (no container here). Run them against a SQL Server container first, port them (batch with `needs: mssql`), and keep the driver that passes them. Fall back to `pymssql` only if the ODBC package cannot be accepted.
- Owner: _undecided_ (licence acceptance is the owner's call)

### 3. Package manager: proposed `uv`
- `uv` with `pyproject.toml` and a committed `uv.lock`; the image installs from the lock (`uv sync --frozen`).
- `uv` is not installed here. Installing it is a change to the machine, so it needs the owner's go-ahead (`pipx install uv` or the official installer). Without it the fallback is `python -m venv` plus `pip` with a hashed `requirements.txt`.
- Owner: _undecided_

### 7. API version prefix: proposed none during the port, `/api/v1` after parity
- Keep every path, status and body identical to `docs/api-inventory.md` while porting; that is what the spec tests and the editor expect, and a prefix change would hide real differences.
- Add a versioned prefix as a separate change once the Python server passes the spec, with the old paths kept as aliases for one release.
- Owner: _undecided_

### 13. QAuth integration style: proposed REST only
- REST is what the converted Node server, `tests/fake_qauth`, the recorded fixtures (`qauth-rest.json`) and the live check against `qubdi/qauth:1.0.1` all cover. OIDC redirect mode would be a new feature and a second test matrix.
- Revisit after the rewrite ships.
- Owner: _undecided_

## Settled or answered by the work done

| # | Question | Answer |
|---|---|---|
| 5 | Repository layout | New folder `python-server/` in the same repo, branch `python-version` (user, 2026-11-30). The spec manifest and fixtures already live there. **Superseded 2026-12-02 (user):** the layout follows QAuth's: the service is `src/qbase/` (with the editor's shared logic as `qbase.shared`), its tests are `tests/`, the image build is `server/`, the editor is `web/`; the Node server was removed from this branch (git tag `node-reference`). |
| 9 | Scope | Backend only; the editor (now in `web/src/`) stays TypeScript (plan assumption, not contradicted). |
| 11 | Docker available | Yes, 29.9.3. Throwaway PostgreSQL works through `bash scripts/test.sh server`. The SQL Server container is not yet tried. |
| 12 | QAuth only, RBAC stays | Decided 2026-11-29. Done in Node: `5777b60`. |
| 16 | Dead local UI in the editor | Leave for now, remove in a later change (plan decision). |

## Later decisions (before step 2 or as named)

| # | Question | Proposal |
|---|---|---|
| 4 | Shared logic strategy | Port with golden vectors (`shared/__tests__` cases). `hash` and `hash-async` stay in the port (the diagram content hash, not passwords). |
| 6 | Editor during the transition | One switch: the editor only talks to `/api`, so the proxy target changes once the Python server passes the spec. |
| 8 | Reviewer of security modules | Owner to name one for auth, crypto box, net guard, readonly guard. Not decidable by the agent. |
| 10 | Node behaviour that looks like a bug | Pin as is during the port (the spec tests describe it); list each in a `known-quirks` note and fix after parity. Known so far: non-admins get 404 (not 403) on `/admin/*`. |
| 14 | Existing local accounts | Link by verified email at first QAuth sign-in (the merged rule), keep the local columns one more release, then drop them in an Alembic migration. A person whose email QAuth has not verified cannot link and is refused. |
| 15 | QAuth version pinned, who keeps the fake in step | Pin 1.0.1. Whoever bumps `QAUTH_VERSION` in `scripts/qauth-integration/run.sh` re-runs the live check and updates `tests/fake_qauth` and `qauth-rest.json` in the same change. |

## Owner approvals still outstanding (from the manifest)

- The 14 files classified `removed` (local sign-in); reasons are in `tests/_spec/manifest.csv`.
- The four `node-specific` candidates: `db-client`, `close-in-flight`, `server-wiring`, `shutdown`. Each needs a Python equivalent or an approved exclusion.
- The `hash-async` event-loop case.
- The 17 SQL Server cases count as spec only after they have run green against the container.

## Step 2 decisions (autonomous, 2026-12-01, owner asleep)

Made without asking; change any of them by editing this list and the code it names.

| Decision | Choice | Why |
| --- | --- | --- |
| Python version | 3.14 (owner) | `requires-python = ">=3.14,<3.15"`, image `qbase-pytest:3.14` |
| Project tooling | `uv`, `package = false`; ruff (E501 off, the formatter wraps code), mypy strict | the code runs from `src/`, nothing is installed |
| Database driver and layer | psycopg 3 under SQLAlchemy 2.x async (`db/client.py`); `pyodbc` over ODBC Driver 18 for SQL Server (`introspect/sqlserver.py`), calls run in worker threads | one engine for the app, a sync one for migrations |
| Config | hand-written parsing in `config.py`, not pydantic-settings | the Node error messages (and the 40 config cases) stay exact |
| Config object | frozen dataclass that also reads like a mapping (`{**config}`), snake_case fields | tests build changed copies |
| App construction | `create_app(config, db=None, *, log_stream, qauth, user_rate_limit)` is synchronous and returns a FastAPI app with `await app.close()` | the white-box tests' earlier "async create_app" guess was dropped (`request-timeout` test adjusted) |
| Middleware | one pure-ASGI `ApiShell` (request id, logs, CORS, Origin check, security headers, error answers) | streams (SSE) are never buffered; errors still get the headers |
| Logs | JSON lines with pino's field names (level number, time, pid, hostname, reqId, req, res, responseTime, msg) | operators' log pipelines keep working |
| Unknown routes | Fastify's 404 body (`{message, error: "Not Found", statusCode}`), also for a wrong method | the editor and tests expect it |
| Alembic | one revision per Node migration (revision id = the 4-digit number, because `alembic_version` holds 32 characters), the same SQL files, forward only | a database the Node server migrated is adopted (stamped by the count in `drizzle.__drizzle_migrations`) |
| Migration run | at start, advisory lock 7155001, `lock_timeout` 10 s with retry, as the Node server did | replicas take turns |
| Models | `db/models.py`: 17 tables with the database's own constraint and index names | checked by `test_schema_equality.py` against the migrated database |

Not done yet (next): 2.4 Dockerfile; the diagram body limit per route (the global limit is not enforced yet); the session lookup in the request path
(phase 3.2); first-administrator note and `.env` loading (`lib/env_file`) at start.
