#!/usr/bin/env bash
# Fails when a dependency that ships in the image (uv.lock, without the dev and test groups) has a known vulnerability:
# the Python counterpart of `npm audit --omit=dev`. Same Docker image as the tests; needs network for the advisory data.
#   bash python-server/audit.sh                 what ships
#   AUDIT_ALL_GROUPS=1 bash python-server/audit.sh   the dev and test tools too (the weekly audit)
set -uo pipefail
cd "$(dirname "$0")"
ROOT="$(cd .. && pwd)"
CACHE="${XDG_CACHE_HOME:-$HOME/.cache}/qbase-pytest"
mkdir -p "$CACHE"
IMAGE=qbase-pytest:3.14
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -q -t "$IMAGE" -f Dockerfile.test . >/dev/null || exit 1
GROUPS_ARG="--no-dev"; [ -n "${AUDIT_ALL_GROUPS:-}" ] && GROUPS_ARG="--all-groups"
docker run --rm -e GROUPS_ARG --user "$(id -u):$(id -g)" -e HOME=/tmp/home -e UV_CACHE_DIR=/tmp/home/.cache/uv \
    -e UV_PROJECT_ENVIRONMENT=/tmp/home/venv -v "$ROOT:/work" -v "$CACHE:/tmp/home" -w /work/python-server "$IMAGE" \
    sh -c 'uv export --quiet --frozen $GROUPS_ARG --no-hashes --no-emit-project -o /tmp/requirements.txt && uvx --quiet pip-audit@2.10.1 --requirement /tmp/requirements.txt --no-deps --disable-pip'
