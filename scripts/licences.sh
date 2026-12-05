#!/usr/bin/env bash
# The licence check of what the server image ships (runtime packages of uv.lock, policy in scripts/licences.py): the
# Python counterpart of web/scripts/licences.mjs. Same Docker image as the tests; needs network to install the locked packages.
#   bash scripts/licences.sh
set -uo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/qbase-pytest"
mkdir -p "$CACHE"
IMAGE=qbase-pytest:3.14
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -q -t "$IMAGE" -f Dockerfile.test . >/dev/null || exit 1
docker run --rm --user "$(id -u):$(id -g)" -e HOME=/tmp/home -e UV_CACHE_DIR=/tmp/home/.cache/uv \
    -e UV_PROJECT_ENVIRONMENT=/tmp/home/licence-venv -v "$ROOT:/work" -v "$CACHE:/tmp/home" -w /work "$IMAGE" \
    sh -c 'uv sync --quiet --frozen --no-dev && uv run --quiet --no-sync python scripts/licences.py'
