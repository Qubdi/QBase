<div align="center">

<h1>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo-light.svg" alt="QBase" height="64">
  </picture>
</h1>

**Draw your database schema. Keep it on your own server.**

QBase is an open source database diagram editor. Use it on its own in the browser,
or add the self-hosted backend for accounts, share links and live-database import.

[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)
[![Docker version](https://img.shields.io/docker/v/qubdi/qbase?sort=semver&label=docker&logo=docker&logoColor=white)](https://hub.docker.com/r/qubdi/qbase)
[![Docker pulls](https://img.shields.io/docker/pulls/qubdi/qbase?logo=docker&logoColor=white)](https://hub.docker.com/r/qubdi/qbase)
[![PRs welcome](https://img.shields.io/badge/PRs-welcome-brightgreen)](CONTRIBUTING.md)

[Quick start](#quick-start) • [Features](#features) • [Documentation](#documentation) • [Contributing](#contributing)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/qbase-dark.png">
  <img src="docs/images/qbase-light.png" alt="The QBase editor showing a hospital database schema with coloured areas, notes and relations" width="900">
</picture>

</div>

## Features

- **Draw fast.** Tables, relations, coloured areas, sticky notes and descriptions on one canvas. Six databases: MySQL, PostgreSQL, MariaDB, SQLite, SQL Server and Oracle. Light and dark theme, in English, German, French, Italian and Russian.
- **Start from an example.** Six ready-made schemas, one for each database, to see what a finished diagram looks like.
- **Import from a live database.** PostgreSQL and SQL Server, read-only, with protection against SSRF (the server being tricked into reaching your private network) and saved connections kept encrypted.
- **Re-sync.** Read the database again and keep your layout, colours, areas, notes and descriptions. One undo step.
- **Drift detection.** Check a diagram against its live database and see what changed, with an optional webhook.
- **Schema lint.** 12 rules with settings per diagram, safe one-click fixes, an API endpoint and a command line tool for CI.
- **Accounts and permissions.** Sign-in through [QAuth](docs/CONFIGURATION.md#signing-in-through-qauth) (passwords and two-step verification live there), owner, editor or viewer per diagram, and an audit log.
- **Published versions and share links.** Viewers see numbered published versions, never your working copy. Share links are read-only, use unguessable tokens, expire, can be revoked, are rate limited, and update live.
- **Nothing leaves your server.** No analytics, no GitHub integration, no social links.

<div align="center">

<img src="docs/images/qbase-lint.png" alt="The schema lint panel listing warnings with a Fix button on each" width="900">

<sub>Schema lint finds missing indexes and other problems, and fixes the safe ones in one click.</sub>

</div>

## Quick start

You only need [Docker](https://docs.docker.com/get-docker/) with Compose v2. There is nothing to clone or build: Compose pulls the published image and a PostgreSQL for it.

1. **Make a folder and download the compose file.**

   ```bash
   # a folder for QBase's files
   mkdir qbase && cd qbase

   # download the compose file into it
   curl -fsSLO https://raw.githubusercontent.com/Qubdi/QBase/main/docker-compose.yaml
   ```

2. **Download the settings file and make your secrets.** The example file is a complete `.env`, with every setting and a comment on each. It ships public dummy values for the secrets, so make your own **before the first start**: the database keeps the password it was created with. The `setup` command of `run.sh` makes them for you.

   ```bash
   # save the example settings as your own .env, and the script that fills it in
   curl -fsSL https://raw.githubusercontent.com/Qubdi/QBase/main/.env.example -o .env.example
   curl -fsSLO https://raw.githubusercontent.com/Qubdi/QBase/main/run.sh

   # make .env with random secrets, and a password for QAuth's first administrator
   bash run.sh setup
   ```

   Then open `.env` in an editor and set the address of QAuth's first administrator (the bundled QAuth makes that account once, at its first start; `example.com` has no mailbox):

   ```bash
   QAUTH_ADMIN_EMAIL=you@your-company.example
   ```

   `QAUTH_ADMIN_PASSWORD` is the password `setup` made for that account: it is in `.env`, and QAuth lets you change it later. Without both `QAUTH_ADMIN_EMAIL` and `QAUTH_ADMIN_PASSWORD` the bundled QAuth stops at its start and `docker compose up` fails.

   Without `run.sh`, save the example as `.env` yourself (`curl -fsSL .../.env.example -o .env`) and replace the dummy values with your own, made with `openssl rand -hex 24`: `QBASE_POSTGRES_PASSWORD` (letters and digits only), `QBASE_CONNECTION_KEY`, `QAUTH_POSTGRES_PASSWORD`, `QAUTH_SECRET_KEY`, and `QAUTH_ADMIN_PASSWORD` (12 or more characters with upper and lower case, a digit and a symbol).

   Leave `QBASE_QAUTH_URL` empty to use the bundled QAuth; fill it, and `QBASE_QAUTH_CLIENT_ID`, only to use a QAuth of your own (see docs/CONFIGURATION.md). Keep `.env`: if `QBASE_CONNECTION_KEY` is lost or changed, saved database connections can no longer be read; if `QAUTH_SECRET_KEY` is lost, everyone signs in again. While a dummy value is still in use, the server prints a warning in its log (`docker compose logs app`).

   Everything else has a default that suits one machine, so change it only if you need to: `QBASE_APP_PORT` (8080), `QBASE_APP_BIND_IP` to reach QBase from other machines, or `QBASE_VERSION` (remove the `#`) to pin a release. `QBASE_SECRETS_KEY` is an optional extra secret; the comments in the file explain it.

   On Windows run these commands in Git Bash or WSL.

3. **Start QBase.**

   ```bash
   docker compose up -d                     # pulls QBase and PostgreSQL, then starts both
   docker compose ps                        # optional: db should say healthy and app running
   ```

4. **Open the editor and sign in.**

   Go to <http://localhost:8080> and sign in through QAuth. The first person to sign in becomes the administrator, unless `QBASE_ADMIN_EMAIL` is set: then only that address does.

Day to day, in the same folder:

```bash
docker compose down                           # stop; your data stays in a Docker volume
docker compose up -d                          # start again
docker compose pull && docker compose up -d   # update to the newest release
```

**Before you update, back up** (the commands are in [Operating QBase](docs/OPERATIONS.md#backing-up-updating-and-going-back)): QBase's database migrations only go forward and cannot be undone, so the way back to an earlier release is to restore the backup you took first, then start the earlier version (`QBASE_VERSION` in `.env`).

QBase listens on `127.0.0.1` only; see [Run QBase](docs/INSTALL.md) to reach it from other machines or to pin a version.

**Only want to try the editor?** With Node 24 (see `web/.nvmrc`) it runs on its own in your browser, with no server and no account. Diagrams stay in the browser.

```bash
git clone https://github.com/Qubdi/QBase.git
cd QBase/web
npm install
npm run dev              # http://localhost:5173
```

More ways to run it, such as building the image from a clone, your own PostgreSQL, or running from source with the backend, are in [Run QBase](docs/INSTALL.md).

## Documentation

| Guide | What is in it |
| --- | --- |
| [Run QBase](docs/INSTALL.md) | Docker with the bundled or your own PostgreSQL, running from source, day-to-day commands |
| [Configuration](docs/CONFIGURATION.md) | The `.env` files and every backend setting |
| [Security](docs/SECURITY-MODEL.md) | Signing in (QAuth), read-only database import |
| [Operating QBase](docs/OPERATIONS.md) | Upgrading, backups, scaling, notes for large installations |
| [Schema lint in CI and the API](docs/API-AND-CI.md) | The lint command line tool and the read-only history endpoints |
| [Development](docs/DEVELOPMENT.md) | Running the tests and the browser checks |

## What is in this repository

| Part | Where | Stack |
| --- | --- | --- |
| Editor | `web/` (`web/src/`) | React 19, TypeScript, Vite, Tailwind, `@xyflow/react`, Dexie |
| Backend (optional; always in the Docker image) | `src/qbase/` (image build: `server/`) | Python 3.14, FastAPI, SQLAlchemy and Alembic, PostgreSQL |
| Shared logic | `web/shared/` | Pure TypeScript with no dependencies: `reconcile`, drift classification, `lint` |
| Design references | `design/` | Decision records and screenshots of the interface options that were tried; not part of the app, and left out of the Docker image |
| Agent skills | `.claude/skills/` | Third-party instruction packs for AI coding assistants such as Claude Code; not part of the app, left out of the Docker image, and not covered by QBase's licence (each has its own, see [NOTICE](NOTICE)) |

Supported browsers: Safari 16.4 and newer, Chrome and Edge 111 and newer, Firefox 128 and newer. An older browser shows a short notice asking for an update instead of a blank page.

## Contributing

Contributions are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) first; it covers pull requests, commit messages and the contributor licence agreement. Found a bug? [Open an issue](https://github.com/qubdi/qbase/issues/new?labels=bug). Please follow our [Code of Conduct](CODE_OF_CONDUCT.md). To report a security problem, see [SECURITY.md](SECURITY.md).

## License

QBase is licensed under the [Apache License, Version 2.0](LICENSE): free to use, modify, self-host and redistribute, for personal and commercial use alike, including offering it to others as a service. Keep the licence and the [NOTICE](NOTICE) with any copy you distribute, and mark files you changed. Third-party material keeps its own licence (see [NOTICE](NOTICE)); the licence gives no right to use the Qubdi name or logo or the trademarks of the database makers shown in the picker.

## Acknowledgements

QBase is inspired by [ChartDB](https://github.com/chartdb/chartdb), the open source
database diagram editor. The QBase editor was written from scratch and shares no
meaningful code with it; the idea of a quick, friendly diagram editor for SQL
databases is theirs, and we are grateful for it. Other credits (shadcn/ui, the
fonts and the dependencies) are in [NOTICE](NOTICE).
