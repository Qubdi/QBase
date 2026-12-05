#!/bin/sh
# The Postgres image is pinned by digest in five places: docker-compose.yaml
# (which Dependabot updates), the service containers of CI and publish, the test runner and the
# load-test compose file. The image that docker-compose.yaml runs must be the same one,
# digest and all, in every one of them, or the tests run on a different database than
# the one that ships. CI's server matrix also pins the oldest supported major (docs/INSTALL.md
# says PostgreSQL 16 or newer): that pin may differ, but it has to be digest-pinned too.
# Run from the repository root.
set -eu

files="docker-compose.yaml .github/workflows/ci.yaml .github/workflows/publish.yaml scripts/load/docker-compose.yml scripts/run-tests.sh"
pin='postgres:[0-9a-z.-]+@sha256:[0-9a-f]{64}'
# a file with no pin at all is a failure too: it would run an unpinned image
for file in $files; do
    if ! grep -Eq "$pin" "$file"; then
        echo "$file has no digest-pinned Postgres image." >&2
        exit 1
    fi
done
# the image the compose file ships, by its tag (postgres:19-alpine), is the one that has to match everywhere
tag=$(grep -Eho "$pin" docker-compose.yaml | head -n 1 | sed 's/@.*//')
for file in $files; do
    if ! grep -Eq "$tag@sha256:[0-9a-f]{64}" "$file"; then
        echo "$file does not pin $tag, the image docker-compose.yaml runs." >&2
        exit 1
    fi
done
pins=$(grep -Eho "$tag@sha256:[0-9a-f]{64}" $files | sort -u)
count=$(printf '%s\n' "$pins" | grep -c .)

if [ "$count" -ne 1 ]; then
    echo "$tag is pinned to $count different digests:" >&2
    for file in $files; do
        printf '  %s: ' "$file" >&2
        grep -Eho "$tag@sha256:[0-9a-f]{64}" "$file" | sort -u | tr '\n' ' ' >&2
        echo >&2
    done
    echo "Update them all to the one in docker-compose.yaml." >&2
    exit 1
fi
echo "Postgres is pinned to one image: $pins"
