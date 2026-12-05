# Configuration

[← Back to the README](../README.md)

All settings live in `.env` files, none are hard-coded. `.env` is git-ignored.

- Repository root `.env` (copy `.env.example`): read by `docker compose` and by the editor build. `QBASE_VERSION` picks the published image to run (unset = `latest`, the newest release). It holds the core database credentials (`QBASE_POSTGRES_USER`, `QBASE_POSTGRES_PASSWORD`, `QBASE_POSTGRES_DB`), where it runs (`QBASE_POSTGRES_HOST`, `QBASE_POSTGRES_PORT`; point them at another machine to use an existing Postgres, see Option B), the secrets, and the bind address and port of each service (`*_BIND_IP`, `*_PUBLISH_PORT` / `QBASE_APP_PORT`), `VITE_QUBDI_BACKEND_URL` (where `npm run dev` finds the backend; the image needs no such setting).
- The backend settings below can also be put in the root `.env`: `docker-compose.yaml` passes them to the server, except `QBASE_DATABASE_URL` (built from the `POSTGRES_*` values), `QBASE_PORT` (3001 inside the container; `QBASE_APP_PORT` is the one you choose) and `QBASE_HOST`, `QBASE_WEB_DIR` and `QBASE_CORS_ORIGIN`, which the image sets or does not need.
- The root `.env.example` ships dummy values for the four secrets Compose requires, `QBASE_POSTGRES_PASSWORD`, `QBASE_CONNECTION_KEY`, `QAUTH_POSTGRES_PASSWORD` and `QAUTH_SECRET_KEY`, so that QBase starts straight away. They are public: replace them before the first start (`bash run.sh setup` does it for you), because the database keeps the password it was created with. The server prints a warning in its log while it runs on any of them. Every other key and password in the file is blank.
- `server/.env.example` lists every backend setting with its default, keys and passwords blank. Run outside Docker, the backend reads the `.env` of the directory it is started in (the repository root), so the settings can go into the root `.env` of the first bullet.

## Backend settings

Every setting is written with the `QBASE_` prefix (`QBASE_SESSION_DAYS`), as QAuth's are written `QAUTH_`, so QBase's `.env` can be merged with another product's without a clash. The server also still accepts the name without the prefix (`SESSION_DAYS`), so an `.env` or a script written before the prefix keeps working; when both are set the prefixed one wins, and an empty prefixed one is ignored. `bash run.sh setup` renames the settings of an existing `.env`. A message about a bad value names the setting the way you wrote it. Variables that Compose alone reads (`QBASE_VERSION`, `QBASE_PUBLIC_URL`, `QBASE_SUBNET`, the `QBASE_POSTGRES_*` and `QBASE_APP_*` ones, and `QAUTH_CPUS` and `QAUTH_MEM_LIMIT`, which size the bundled QAuth container) and the settings of the bundled QAuth (`QAUTH_*`) are not server settings.

| Variable | Default | Meaning |
| --- | --- | --- |
| `QBASE_DATABASE_URL` | none, required | Where QBase stores its own data |
| `QBASE_HOST` | `127.0.0.1` (`0.0.0.0` in the Docker image) | Interface the server listens on |
| `QBASE_PORT` | `3001` | HTTP port |
| `QBASE_WEB_DIR` | unset (set in the Docker image) | Folder holding the built editor. When set, the server serves the editor too and the API moves under `/api`; unset = API only, at the root |
| `QBASE_CORS_ORIGIN` | unset | One exact origin (`https://editor.example.com`: no path, no trailing slash, no `*`; the server refuses to start otherwise) of the editor when it runs on another host (`npm run dev`); not needed in the image, where editor and API share one address |
| `QBASE_CONNECTION_KEY` | unset | Encrypts saved database passwords and the tokens of active share links (at least 32 characters; the server refuses a shorter one at start unless `QBASE_ALLOW_SHORT_KEYS=1`, which keeps an older key of 16 to 31 characters working and is warned about). Saving connections, and with them drift checks and re-syncs, need it; without it a share link's URL is shown only once, when it is created or regenerated |
| `QBASE_SECRETS_KEY` | unset | Seals what QBase keeps for QAuth: the refresh token of each sign-in. At least 32 characters (same rule as `QBASE_CONNECTION_KEY`). Unset = `QBASE_CONNECTION_KEY` is used; **one of the two is required**. If it is lost, everybody has to sign in again |
| `QBASE_ALLOW_SHORT_KEYS` | unset | `1` or `true` lets the server start with a `QBASE_CONNECTION_KEY` or `QBASE_SECRETS_KEY` of 16 to 31 characters (it is warned about at start). Without it such a key stops the server, because the key is the only entropy in every key derived from it. Keys under 16 characters are always refused |
| `QBASE_QAUTH_URL` | **required** | Where QAuth is, as this server reaches it (`https://id.example.com`, with `http://` or `https://`). QAuth is the only sign-in: the server does not start without it |
| `QBASE_QAUTH_CLIENT_ID` | **required** | The client id QAuth gave this app when it was registered there |
| `QBASE_ADMIN_EMAIL` | empty | The one address that becomes QBase's administrator when it first signs in through QAuth. Nobody else does, however early they sign in (QAuth's own administrator among them). Empty = the very first person to sign in becomes the administrator. It only decides who gets the role when an account is first made: an account that already exists keeps its role (change it under *Admin > Users*) |
| `QBASE_INTROSPECT_ALLOW_HOSTS` | empty | Hosts, IPs or IPv4 CIDRs the server may connect to even if private (loopback, `10.x`, ...). Blocked by default. A bad entry stops the server at start, and a range wider than `/8` is refused |
| `QBASE_INTROSPECT_ALLOW_PRIVILEGED` | unset | `1` lets a SQL Server import log in as a `sysadmin` or `db_owner`; by default such a login is refused. Use a read-only login instead |
| `QBASE_WEBHOOK_ALLOW_HOSTS` | empty | Same format, for drift webhooks only: hosts, IPs or IPv4 CIDRs a webhook may POST to even if private, and the only hosts that may use plain `http://` (every other webhook must be `https://`). A database allow-list does not open webhook targets, and the other way round |
| `QBASE_DB_POOL_MAX` | `10` | Most connections one server process opens to its database |
| `QBASE_DB_STATEMENT_TIMEOUT_SECONDS` | `120` | Seconds a statement may run before the database cancels it; `0` for no limit |
| `QBASE_SNAPSHOT_KEEP` | `200` | Newest snapshots kept per diagram; `0` keeps them all |
| `QBASE_AUTO_PUBLISH_COALESCE_SECONDS` | `300` | While auto-publish is on, a save rewrites the person's latest auto snapshot when it is younger than this, instead of adding a copy; `0` adds one every save |
| `QBASE_AUDIT_SAVE_MINUTES` | `60` | A save is logged once per person and diagram in this many minutes; `0` logs every save |
| `QBASE_SHARE_RATE_LIMIT` | `60` | Public share requests per minute per IP |
| `QBASE_COOKIE_SECURE` | `auto` | The session cookie's `Secure` flag: `true`, `false`, or `auto` (only on requests that arrived over HTTPS; behind a proxy also set `QBASE_TRUST_PROXY`, or the server warns at start that the cookie goes out without `Secure`). A Secure cookie is named `__Host-qbase_session`, otherwise `qbase_session`; either name is accepted |
| `QBASE_AUTH_RATE_LIMIT` | `20` | Sign-in and change-password calls per minute per client address |
| `QBASE_AUTH_MAX_FAILURES` | `10` | Failed sign-ins (or wrong current passwords) from one address before it is locked out of an account; failures from all addresses together lock the account at five times this |
| `QBASE_AUTH_LOCKOUT_MINUTES` | `15` | How long a locked address, or a locked account, waits. One address locks only itself. Failures from many addresses together can lock an account for every new address, but an address the person signed in from in the last 30 days still has its password checked, so strangers cannot keep the owner out |
| `QBASE_SESSION_DAYS` | `30` | Longest a session lasts, in days (1 to 3650) |
| `QBASE_SESSION_IDLE_DAYS` | `14` | A session unused for this many days ends early; `0` = only `QBASE_SESSION_DAYS` applies |
| `QBASE_TRUST_PROXY` | unset | Behind a reverse proxy: the number of proxies in front of the server (`1` for one), or their addresses, comma separated. `true` is refused, because any visitor can send `X-Forwarded-For` |
| `QBASE_LINT_RATE_LIMIT` | `30` | Schema lint calls per minute per user |
| `QBASE_OUTBOUND_RATE_LIMIT` | `20` | Connections to your databases (import, re-sync, drift checks) per minute per user |
| `QBASE_BODY_LIMIT_KB` | `1024` | Largest request body on ordinary routes, in KB |
| `QBASE_DIAGRAM_BODY_LIMIT_MB` | `25` | Largest request body on the routes that carry a whole diagram, in MB. Saving a diagram blocks the server's event loop while it is parsed, checked and written, about 0.9 s at 40 MB and roughly 0.5 s at 25 MB, and every other request waits that long. Raise it only if a diagram of yours is larger |
| `QBASE_DRIFT_CACHE_SECONDS` | `300` | Opening a diagram reuses a drift report this young while the diagram and its settings are unchanged; `0` always reads the database |
| `QBASE_DRIFT_REPORT_KEEP` | `50` | Newest drift reports kept per diagram; `0` keeps them all |
| `QBASE_DEAD_LINK_KEEP_DAYS` | `30` | Share links revoked or expired this many days ago are deleted; `0` keeps them all |
| `QBASE_AUDIT_RETENTION_DAYS` | `365` | Audit rows older than this many days are deleted; `0` keeps them all |
| `QBASE_SSE_MAX_PER_LINK` | `100` | Most live viewers one share link may have at once |
| `QBASE_SSE_MAX_PER_IP` | `20` | Most live viewers one client address may have at once, over all links |
| `QBASE_SSE_MAX_LOCK_PER_USER` | `20` | Most lock event streams one signed-in user may have open at once (one per editor tab), counted per server process |
| `QBASE_SSE_HEARTBEAT_SECONDS` | `25` | Seconds between pings on a live stream (1 to 3600); each re-checks a signed-in viewer's session and names the newest version |
| `QBASE_LOG_LEVEL` | `info` | `fatal`, `error`, `warn`, `info`, `debug`, `trace` or `silent` |


## Signing in through QAuth

QAuth is the only sign-in: the people live there. QBase's sign-in screens call it. Register QBase in QAuth as an app (its own pool of people, or a group shared with your other apps), then set `QBASE_QAUTH_URL`, `QBASE_QAUTH_CLIENT_ID` and a `QBASE_SECRETS_KEY` (or `QBASE_CONNECTION_KEY`; the QAuth refresh token kept with a session is encrypted with it). QBase has no passwords, two-step codes, sign-up or setup token of its own. *Admin > Users > New user* makes the person at QAuth, through QAuth's REST API and as the signed-in administrator (an invitation to QBase's pool, used at once with the email and password typed), and then their QBase account. QAuth must accept it: the administrator has to be an administrator of QBase's pool there (the first one, `QBASE_ADMIN_EMAIL`, is), and QAuth asks for their own password (and code) first. A person promoted to administrator only in QBase can use QBase's admin pages but cannot create people until QAuth makes them an administrator of the pool. QAuth 1.0.1 is the version this was tested against.

- **QAuth decides who the person is**: the password, the lockout, two-step verification, password changes and resets. The sign-in form, the second-step form and change-password call QAuth. Two-step is set up on QAuth's own pages, so QBase hides its own.
- **QBase decides what they may do**: its administrators, projects and diagram access stay QBase's, keyed on QAuth's person id (`users.qauth_sub`). The first person to sign in becomes QBase's administrator, so decide who may sign in at QAuth before you open the address; QBase's admin page can make others. An existing local account is linked when QAuth has verified the same address (its projects and diagrams carry over); an unverified address is refused (`account_exists`).
- **Accounts are made at QAuth** (an invitation, or its self sign-up). QBase has no sign-up, no "create user" and no password reset of its own (`managed_by_qauth`).
- **Sessions**: after QAuth vouches for the person, QBase opens its own session as before. Every five minutes a session asks QAuth whether the person is still signed in there (a refresh): signing out at QAuth, a password change or a disabled account ends the QBase session too. If QAuth cannot be reached the session keeps working and asks again on the next request. Signing out of QBase signs out at QAuth.
- **Client address**: QAuth throttles by client address and sees QBase as the client, so QBase sends the browser's address in `X-Forwarded-For`; set `QAUTH_TRUSTED_PROXIES` at QAuth to QBase's address so it is believed, and `QBASE_TRUST_PROXY` here as for any proxy.

### The bundled QAuth, and using your own

`docker compose up -d` starts, next to QBase, one QAuth, kept in its own database (`qauth` unless you name another, with its own login) on the same PostgreSQL as QBase's. When that QAuth starts it first makes that database and login if they are missing (`QAUTH_DB_PROVISION`, below), and then, if they are missing (its `QAUTH_INIT_*` settings, which Compose fills in from `.env`): QAuth's first administrator from `QAUTH_ADMIN_EMAIL` and `QAUTH_ADMIN_PASSWORD`, QBase as an app with the id `QBASE_QAUTH_CLIENT_ID` (`qbase` unless you choose another), and, if `QBASE_ADMIN_EMAIL` and `QBASE_ADMIN_PASSWORD` are set, QBase's own first administrator, a different person from QAuth's (QAuth's administrator does not become one: QBase makes only `QBASE_ADMIN_EMAIL` an administrator). QBase starts once QAuth is healthy, so the id is already there. Nothing that exists is changed, so it is safe on every start; changing the password in `.env` later does nothing: change it in QAuth. All of it is set in the same `.env` as QBase (see "QAuth, bundled" in `.env.example`); `bash run.sh setup` makes the secrets.

- QAuth's own pages (two-step setup, invitations, administration) are at `QAUTH_PUBLIC_URL`, <http://localhost:8081> by default. Behind a reverse proxy set `QAUTH_PUBLIC_URL`, `QBASE_PUBLIC_URL` and, on https, `QAUTH_COOKIE_SECURE=true`.
- QBase reaches it at `http://qauth:8080` on the Compose network and sends the browser's address in `X-Forwarded-For`; QAuth believes it only from the network named by `QBASE_SUBNET`.
- **Who makes QAuth's database and login** is set in `.env`:
  - `QAUTH_DB_PROVISION=true` (the default): QAuth makes them itself when it starts, if they are missing, from `QAUTH_POSTGRES_DB`, `QAUTH_POSTGRES_USER` and `QAUTH_POSTGRES_PASSWORD` (`qauth`, `qauth` and the password). It uses a privileged connection to the PostgreSQL (QBase's own login, built from `QBASE_POSTGRES_*`, unless you set `QAUTH_DB_ADMIN_URL`), once at start, and keeps the login's password in step with `.env`, so changing `QAUTH_POSTGRES_PASSWORD` later just works. It never drops anything or changes a database that exists. This replaces the one-shot `qauth-db-init` container that older versions ran.
  - `QAUTH_DB_PROVISION=false`: you make the database and login yourself, before QAuth starts, and also set `QAUTH_DB_ADMIN_URL=` (empty) so that QBase's PostgreSQL login is not handed to QAuth for nothing.
  - To keep QAuth's database on another PostgreSQL, set `QAUTH_POSTGRES_HOST` and `QAUTH_POSTGRES_PORT`, and give `QAUTH_DB_ADMIN_URL` for that server (or make the database there yourself with `QAUTH_DB_PROVISION=false`).
  - With provisioning on, the privileged login (and the first administrators' passwords) stay in the QAuth container's environment for as long as it runs. Once QAuth has started once, take them away: `docker compose -f docker-compose.yaml -f docker-compose.qauth-provisioned.yaml up -d qauth` (and the same pair of files for later `up`s). That file turns provisioning off and empties `QAUTH_DB_ADMIN_URL` and the `QAUTH_INIT_*` passwords; what QAuth stored stays. Alternatively make the database yourself (`false`) from the start. The bundled PostgreSQL's one login is a superuser by design (it is QBase's own too); for a least-privilege setup give QBase a PostgreSQL of your own and a plain login.
- **A QAuth you run yourself, shared by several apps** (it has its own database, however it is run): register QBase there as an app, put its address in `QBASE_QAUTH_URL` and the id in `QBASE_QAUTH_CLIENT_ID`, and start the database and then only the app: `docker compose up -d --wait db`, then `docker compose up -d --no-deps app` (with a PostgreSQL of your own for QBase, only the second). `--no-deps` skips the bundled QAuth and also the bundled database, which is why the first command is there. The bundled QAuth then stays off, and no `QAUTH_*` value is needed in `.env`. The QAuth you run must have `QAUTH_OIDC_PROVIDER_ENABLED=true` and `QAUTH_REFRESH_IN_BODY=true`, and its `QAUTH_TRUSTED_PROXIES` must include the address QBase calls it from.
- The id QBase is registered with is the one you set in `QBASE_QAUTH_CLIENT_ID`, so it does not change when volumes are lost; QAuth finds the app again by that id.

`scripts/qauth-integration/run.sh` starts the real QAuth image (`qubdi/qauth` from Docker Hub) and a real QBase in Docker and drives the whole flow (sign-in, two-step, QBase roles, password change, a sign-in ended at QAuth, sign-out).

## Personal data QBase keeps, and erasure

- **Accounts:** the email address, and (for an account not signed in through QAuth) a password hash; with two-step on, an encrypted secret and hashed recovery codes. A QAuth account also keeps QAuth's person id.
- **Sessions:** a hashed session id, when it was made and last used, and the browser's user-agent text (at most 200 characters). A QAuth session also keeps QAuth's refresh token, encrypted. Sessions are deleted when they expire, on sign-out, and with their account.
- **Audit log:** who did what and when, with a little detail (for a database read: its dialect and host, never the user, database name or password). Rows are removed after `QBASE_AUDIT_RETENTION_DAYS` days.
- **The request log** (standard output) keeps the method, path, status and caller address; query-string values are replaced by `[redacted]`, and a share link's token is hidden.
- **Erasure:** an administrator deletes an account on the Users page; its sessions go with it. Deleting an account does **not** delete the person at QAuth (that is a separate system with its own records): remove them there too, or they can sign in to QBase again and get a new, empty account.
