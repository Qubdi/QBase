#!/usr/bin/env bash
# Runs the tests: unit, migrations and the black-box suite against the server.
#
#   bash scripts/run-tests.sh [pytest args]      e.g.  tests/blackbox -k health
#
# Python 3.14 comes from a Docker image (the host has no venv or pip, and 3.14 is what ships); the host's Node is
# mounted because it runs the fake QAuth. A throwaway PostgreSQL is started unless TEST_PG_PORT names one. Set QBASE_URL
# to test a server that is already running instead of starting one.
set -uo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"

NODE_HOME="${NODE_HOME:-$(dirname "$(dirname "$(command -v node || echo "$HOME/.local/node/bin/node")")")}"
[[ -x "$NODE_HOME/bin/node" ]] || { echo "node not found (set NODE_HOME)" >&2; exit 1; }
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/qbase-pytest"
mkdir -p "$CACHE"
IMAGE=qbase-pytest:3.14
PG_IMAGE=postgres:19-alpine@sha256:cac45fb483caee3668946088a1c0532db89d5285c28dbfeac889b4068296e06f   # keep equal to docker-compose.yaml (.github/scripts/check-postgres-digest.sh checks it)

# always build: Docker's layer cache makes it instant when nothing changed, and a stale image (built before a
# Dockerfile.test change, for example without the ODBC library) is never reused
docker build -q -t "$IMAGE" -f Dockerfile.test . >/dev/null || exit 1

PG_CONTAINER=""
stop_pg() { [[ -n "$PG_CONTAINER" ]] && docker rm -f "$PG_CONTAINER" >/dev/null 2>&1; }
trap stop_pg EXIT
if [[ -z "${TEST_PG_PORT:-}" ]]; then
    password=$(od -An -N12 -tx1 /dev/urandom | tr -d ' \n')
    PG_CONTAINER="qbase-spec-pg-$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')"
    docker run -d --name "$PG_CONTAINER" -e POSTGRES_USER=qbase -e POSTGRES_PASSWORD="$password" \
        -p 127.0.0.1::5432 "$PG_IMAGE" -c max_connections=600 >/dev/null || exit 1
    TEST_PG_PORT=$(docker port "$PG_CONTAINER" 5432/tcp | head -n 1 | sed 's/.*://')
    export TEST_PG_USER=qbase TEST_PG_PASSWORD="$password"
    i=0
    until docker exec "$PG_CONTAINER" pg_isready -q -h 127.0.0.1 -U qbase >/dev/null 2>&1; do
        i=$((i + 1)); [[ $i -gt 60 ]] && { echo "PostgreSQL did not start" >&2; exit 1; }
        sleep 1
    done
    export TEST_PG_PORT
fi

# the host network lets the container reach PostgreSQL and the servers it starts on 127.0.0.1
docker run --rm --memory "${TEST_MEMORY:-3g}" --memory-swap "${TEST_MEMORY:-3g}" --network host --user "$(id -u):$(id -g)" \
    -e HOME=/tmp/home -e UV_CACHE_DIR=/tmp/home/.cache/uv \
    -e UV_PROJECT_ENVIRONMENT=/tmp/home/venv \
    -e NODE=/opt/node/bin/node -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONPATH=/work/src \
    -e MSSQL_SA_PASSWORD -e MSSQL_PORT -e REQUIRE_MSSQL -e TEST_PG_PORT -e TEST_PG_USER -e TEST_PG_PASSWORD -e TEST_PG_HOST -e QBASE_URL -e QBASE_START_CMD -e QBASE_START_CWD \
    -v "$ROOT:/work" -v "$NODE_HOME:/opt/node:ro" -v "$CACHE:/tmp/home" \
    -w /work "$IMAGE" \
    sh -c 'ldconfig -p | grep -q libodbc || { echo "libodbc is missing from the test image: rebuild it (docker build -f scripts/Dockerfile.test)" >&2; exit 1; }
        uv sync --quiet --group test && uv run --quiet pytest "$@"' sh "$@"
