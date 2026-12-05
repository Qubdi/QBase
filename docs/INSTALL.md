# Run QBase

[← Back to the README](../README.md)

QBase is two parts: the **server**, which keeps accounts, projects and diagrams in its own PostgreSQL database, and the **editor**, the web app. Pick one way to run them:

| | Where it runs | Which PostgreSQL |
| --- | --- | --- |
| [**A**](#option-a-everything-in-docker-with-the-bundled-postgresql) | Docker | the one bundled with QBase (simplest) |
| [**B**](#option-b-docker-with-your-own-existing-postgresql) | Docker | one you already run |
| [**C**](#option-c-from-source-for-development) | your machine, from source | either |

With Docker (A and B) the server is always on: the image holds the server and the editor, which the server serves itself, so it needs PostgreSQL and the first account you create becomes the administrator (with `QBASE_ADMIN_EMAIL` set, only that address does). Only C can run the editor on its own: without `VITE_QUBDI_BACKEND_URL` it is in local-only mode, with the diagrams kept in your browser and no accounts, projects, share links or live-database import.

You need Git for all of them, [Docker](https://docs.docker.com/get-docker/) with Compose v2 for A and B (`docker compose version` should work), and Node 24 for C (the version in `.nvmrc`). Commands are for a Bash shell; in Windows PowerShell `cp` works the same, and Git Bash has `openssl`.

A secret in these steps means a long random string. Make one with `openssl rand -hex 24`, or with Node: `node -e "console.log(require('crypto').randomBytes(24).toString('hex'))"`.

## Option A: everything in Docker, with the bundled PostgreSQL

1. **Get the code.**

   ```bash
   git clone https://github.com/Qubdi/QBase.git
   cd QBase
   ```

2. **Make your settings and start it.**

   ```bash
   bash run.sh setup        # makes .env with random secrets
   docker compose up -d     # pulls the published image and starts it with the bundled PostgreSQL
   ```

   `bash run.sh setup` makes `.env` from `.env.example` and replaces its two dummy secrets (`QBASE_POSTGRES_PASSWORD` and `QBASE_CONNECTION_KEY`) with random values; it never changes a value you have already set. `docker compose up -d` pulls `qubdi/qbase` from Docker Hub (the editor and its API in one, for amd64 and arm64) as `latest`, the newest release; set `QBASE_VERSION` in `.env` to pin another one (such as `1.0.1`). Both need only Docker; on Windows run `run.sh` in Git Bash or WSL.

   Keep `.env`: it holds your passwords and keys, and losing `QBASE_CONNECTION_KEY` makes saved database connections unreadable. QBase signs people in only through [QAuth](CONFIGURATION.md#signing-in-through-qauth), and Compose starts one for you (in its own database on the same PostgreSQL, which QAuth makes itself when it starts) and registers QBase there. Before the first start set two addresses in `.env`: `QAUTH_ADMIN_EMAIL`, the administrator of QAuth itself, and `QBASE_ADMIN_EMAIL`, QBase's own administrator, a different person (only that address becomes QBase's administrator); `run.sh setup` makes the passwords (`QAUTH_ADMIN_PASSWORD` and `QBASE_ADMIN_PASSWORD`, kept in `.env`) and the QAuth secrets. QAuth's own pages are at <http://localhost:8081>. To use a QAuth you run yourself instead, see [the bundled QAuth](CONFIGURATION.md#the-bundled-qauth-and-using-your-own). `QBASE_SECRETS_KEY` is optional: it encrypts the QAuth refresh tokens kept with sessions (unset = `QBASE_CONNECTION_KEY`).

   **The same by hand**, if you prefer: `cp .env.example .env`, then replace the dummy `QBASE_POSTGRES_PASSWORD` and `QBASE_CONNECTION_KEY` in it (each a long random string, e.g. `openssl rand -hex 24`; `QBASE_CONNECTION_KEY` needs at least 32 characters). Compose starts on the dummy values too, but they are public: change them before the first start, because the database keeps the password it was created with. The server prints a warning while it runs on either. Compose refuses to start if either is left empty.

3. **Or build the image from your checkout** instead of pulling it, to run your own changes:

   ```bash
   bash run.sh start
   ```

   It makes `.env` as above if there is none, builds the image from your checkout, starts QBase with its bundled PostgreSQL, waits until both are healthy, and prints the address. The first build takes a few minutes. By hand: `docker compose -f docker-compose.yaml -f docker-compose-build.yaml up -d --build --wait`. If `docker compose up -d` stops with "not found" (a pinned `QBASE_VERSION` that is not published), this is the way to get a working image.

4. **Open the editor** at <http://localhost:8080> and sign in through QAuth with `QBASE_ADMIN_EMAIL` and `QBASE_ADMIN_PASSWORD`. That person is the administrator (QAuth's own administrator signs in at <http://localhost:8081> and is not one of QBase). QBase has no sign-up of its own. The administrator makes people under *Admin > Users > New user* (email and a temporary password; QBase makes the person at QAuth for them and asks for the administrator's own password to confirm it), then gives them access to projects. People can also be invited at QAuth's own pages.

5. **Check that it is up** (optional). `db` should be `healthy` and `app` `running` (its health says `starting` for the first half minute).

   ```bash
   docker compose ps
   curl http://localhost:8080/health      # {"ok":true}
   ```

   In PowerShell `curl` is a different command: open <http://localhost:8080/health> in a browser instead.

Day to day:

```bash
docker compose logs -f app        # follow the log
docker compose down               # stop; your data stays in the postgres19-data volume
docker compose up -d              # start again
docker compose pull && docker compose up -d   # update (to latest, or to the QBASE_VERSION in .env): back up first, see below
docker compose down -v            # stop AND delete all data
```

**Back up before you update.** The database migrations only go forward, so the way back to an earlier version is to restore the backup you took before the update. The commands, for both the update and the way back, are in [Operating QBase](OPERATIONS.md#backing-up-updating-and-going-back).

To try a change before it is published, build the image from your checkout instead of pulling it. It gets the Docker Hub name, `qubdi/qbase:<QBASE_VERSION>`, so once tested it can be pushed as it is. Use a tag of its own: with no `QBASE_VERSION` the build is tagged `latest`, which hides the published one on this machine until the next `docker compose pull`.

```bash
QBASE_VERSION=1.3.0-rc1 docker compose -f docker-compose.yaml -f docker-compose-build.yaml up -d --build
QBASE_VERSION=1.3.0-rc1 docker compose -f docker-compose.yaml -f docker-compose-build.yaml push app
```

That image is for your machine's platform only; releases from the tag workflow are built for amd64 and arm64.

`bash run.sh` opens a menu of these: `start` (first time: `.env`, build and start), `setup` (only `.env`), `build`, `rebuild`, `up`, `down`, `down -v`, `push` (it asks for the version); `bash run.sh build 1.0.5` runs one directly, and `bash run.sh help` lists them.

To publish an image by hand, `bash run.sh push <version>` pushes the image you built as `qubdi/qbase:<version>` to Docker Hub, and `bash run.sh push <version> --all-platforms` builds it for amd64 and arm64 first (push only the image built for your machine and `latest` would lose the other platform). A stable version also becomes `latest`, replacing the previous one, which stays on Docker Hub under its own version tag (the script prints its digest and the command to put it back); a prerelease such as `1.0.5-rc1` never moves `latest`, and `--no-latest` leaves it alone too. It asks before pushing, and the image is not scanned or signed as the tag workflow's is.

QBase listens on `127.0.0.1` only. To reach it from other machines, set `QBASE_APP_BIND_IP` in `.env` (or put a reverse proxy in front). QAuth's own pages are on `127.0.0.1` too: set `QAUTH_BIND_IP` to reach them from other machines, and `QAUTH_PUBLIC_URL` to the address people use for them. The editor and its API share one address, so there is no CORS or backend URL to set; behind a reverse proxy, also set `QBASE_TRUST_PROXY`. See [Configuration](CONFIGURATION.md).

## Option B: Docker, with your own existing PostgreSQL

QBase then does not start a database of its own. You need PostgreSQL 16 or newer. CI runs the whole server test suite on both 16 and 19.

1. **Create an empty database and a role that owns it**, on your PostgreSQL:

   ```sql
   CREATE ROLE qbase LOGIN PASSWORD 'choose-a-password';
   CREATE DATABASE qbase OWNER qbase;
   ```

   That is all it needs. The server creates its own tables when it starts (in `public`, plus an `alembic_version` table that records which migrations ran), so the role does not have to be a superuser and no extension is required.

2. **Make sure the server container can reach it.** Inside a container `localhost` is the container itself, so name the database by an address the container can use:

   - on the same computer as Docker Desktop (Windows, macOS): `host.docker.internal`;
   - on the same Linux computer: the host's address on the Docker network (often `172.17.0.1`), and let PostgreSQL listen on it (`listen_addresses`) and accept it (`pg_hba.conf`);
   - on another machine: its name or IP, with the port open to this machine.

3. **Get the code and create your settings file.**

   ```bash
   git clone https://github.com/Qubdi/QBase.git
   cd QBase
   bash run.sh setup        # makes .env with random secrets (or: cp .env.example .env, then replace the two dummy secrets)
   ```

4. **Point `.env` at your database.**

   ```bash
   QBASE_POSTGRES_HOST=host.docker.internal    # or the name or IP from step 2
   QBASE_POSTGRES_PORT=5432
   QBASE_POSTGRES_USER=qbase
   QBASE_POSTGRES_PASSWORD=choose-a-password
   QBASE_POSTGRES_DB=qbase
   QBASE_CONNECTION_KEY=<a secret>             # at least 32 characters
   QBASE_QAUTH_URL=https://id.example.com      # your QAuth: `--no-deps` below keeps the bundled one off too
   QBASE_QAUTH_CLIENT_ID=qbase                 # the id it gave QBase
   ```

   Use a password of plain letters and digits: Compose pastes it into the connection address as it is, so `@ : / ? # %` would break it. How to set up that QAuth is in [the bundled QAuth, and using your own](CONFIGURATION.md#the-bundled-qauth-and-using-your-own).

5. **Start only the server and the editor.** `--no-deps` is what keeps the bundled database from starting. This pulls the published image; to build it from your checkout instead, add `-f docker-compose-build.yaml` after `-f docker-compose.yaml` and `--build` after `up -d`.

   ```bash
   docker compose up -d --no-deps app
   ```

6. **Check it.**

   ```bash
   docker compose logs app           # contains: QBase server listening on :3001
   curl http://localhost:8080/health # {"ok":true}
   ```

   If the server stops at start, the reason is in that log:

   | The log says | Usually |
   | --- | --- |
   | `password authentication failed` | wrong `QBASE_POSTGRES_USER` or `QBASE_POSTGRES_PASSWORD` |
   | `ECONNREFUSED`, or a timeout | the host or port cannot be reached from the container (step 2, a firewall, `pg_hba.conf`) |
   | `database "qbase" does not exist` | step 1 was skipped, or `QBASE_POSTGRES_DB` is spelled differently |
   | `permission denied` | the role does not own the database (`ALTER DATABASE qbase OWNER TO qbase;`) |

7. **Open the editor** at <http://localhost:8080> and sign in through QAuth, as in Option A.

The Docker setup cannot ask PostgreSQL for SSL, because Compose builds the connection address from the five values above. If your database requires SSL, use Option C with `?sslmode=require` on `QBASE_DATABASE_URL`.

## Option C: from source, for development

1. **Check the tools:** Node 24 for the editor (`node -v`; `nvm use` reads `web/.nvmrc`), and for the server Python 3.14 with [uv](https://docs.astral.sh/uv/) (`uv sync` installs what `uv.lock` pins).

2. **Get a database.** Either start the bundled one:

   ```bash
   git clone https://github.com/Qubdi/QBase.git
   cd QBase
   cp .env.example .env              # replace the dummy QBASE_POSTGRES_PASSWORD and QBASE_CONNECTION_KEY in it (Compose needs both)
   docker compose up -d db           # PostgreSQL on localhost:5433
   ```

   or use your own, created as in step 1 of Option B.

3. **Start the server.** From the repository root:

   ```bash
   uv sync                           # once: the dependencies, from uv.lock (Python 3.14)
   ```

   Add these to the `.env` in the repository root (the server reads the `.env` of the directory it starts in; a variable set in your shell wins over the file; `server/.env.example` lists every setting):

   - `QBASE_DATABASE_URL`: for the bundled database `postgres://qbase:<QBASE_POSTGRES_PASSWORD>@localhost:5433/qbase`; for yours, its own address. Write special characters in the password as `%`-escapes, and add `?sslmode=require` if it needs SSL.
   - `QBASE_CONNECTION_KEY`: a secret of at least 32 characters, e.g. `openssl rand -hex 24` (needed to save database connections; already in `.env` from step 2).
   - `QBASE_QAUTH_URL` and `QBASE_QAUTH_CLIENT_ID`: where QAuth is and the id it gave QBase; `QBASE_SECRETS_KEY`: another secret of at least 32 characters.
   - `QBASE_CORS_ORIGIN=http://localhost:5173`: that is where the editor runs in the next step.

   ```bash
   PYTHONPATH=src uv run python -m qbase
   curl http://localhost:3001/health # {"ok":true}
   ```

4. **Start the editor**, in a second terminal:

   ```bash
   cd web                            # from the repository root
   npm install
   npm run dev                       # http://localhost:5173
   ```

   `.env` from step 2 already has `VITE_QUBDI_BACKEND_URL=http://localhost:3001`. Without that setting the editor runs in local-only mode: it shows no account screens, the diagrams stay in your browser, and accounts, projects, share links and live-database import are not available (schema lint works either way).

5. **Open <http://localhost:5173>** and sign in through QAuth (`QBASE_QAUTH_URL` and `QBASE_QAUTH_CLIENT_ID` in `.env`): the first person to sign in becomes the administrator.
