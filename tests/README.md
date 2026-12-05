# tests

The QBase backend: the FastAPI service in `src/qbase`, its tests, and the spec it was built to (`tests/_spec`). The
Docker image is built from `../server/Dockerfile`. The Node server it replaced is kept in the git tag `node-reference`.

```
bash scripts/run-tests.sh                      every test: unit, migrations and the black-box suite, against this server
bash scripts/run-tests.sh tests/blackbox -k health
QBASE_URL=http://host:port bash scripts/run-tests.sh   a server that is already running
QBASE_START_CMD='...' bash scripts/run-tests.sh        start another target (a command run from the repository root)
bash scripts/lint.sh                           ruff and mypy (strict); --fix lets ruff fix what it can
bash scripts/audit.sh                          known vulnerabilities in the locked dependencies
```

`run-tests.sh` runs pytest on Python 3.14 in Docker (`Dockerfile.test`), starts a throwaway PostgreSQL, and mounts the
host's Node (Node 24 is required to run the Python tests: the fake QAuth and the crypto reference are Node scripts), which runs the fake QAuth. `tests/conftest.py` starts the fake QAuth and the target and
restarts the target per `@pytest.mark.config(...)` group. `tests/helpers.py` ports `node-reference:server/test/helpers.ts`;
`tests/harness/` checks the test doubles themselves (the fake QAuth), apart from the product tests. `tests/faults.py` is a proxy that makes the database refuse or hang. `tests/_spec/` holds the manifest and fixtures.
