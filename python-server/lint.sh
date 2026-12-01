#!/usr/bin/env bash
# ruff and mypy (strict) over python-server/src, in the same Docker image as the tests (no database needed).
#   bash python-server/lint.sh          check
#   bash python-server/lint.sh --fix    let ruff fix what it can
set -uo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/qbase-pytest"
mkdir -p "$CACHE"
IMAGE=qbase-pytest:3.14
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -q -t "$IMAGE" -f Dockerfile.test . >/dev/null || exit 1
FORMAT="--check"; [ "${1:-}" = "--fix" ] && FORMAT=""
docker run -e FORMAT="$FORMAT" --rm --user "$(id -u):$(id -g)" -e HOME=/tmp/home -e UV_CACHE_DIR=/tmp/home/.cache/uv \
    -e UV_PROJECT_ENVIRONMENT=/tmp/home/venv -v "$ROOT:/work" -v "$CACHE:/tmp/home" -w /work/python-server \
    qbase-pytest:3.14 sh -c 'uv sync --quiet --group dev && uv run --quiet ruff check "$@" src ../qbase_shared && uv run --quiet ruff format $FORMAT src ../qbase_shared && uv run --quiet mypy' sh "$@"
