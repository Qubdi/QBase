# python-server

The QBase backend: the FastAPI service in `src/qbase_server`, its tests, and the spec it was built to (`tests/_spec`). The
Docker image is built from `../server/Dockerfile`. The Node server it replaced is kept in the git tag `node-reference`.

```
bash python-server/run-tests.sh                      every test: unit, migrations and the black-box suite, against this server
bash python-server/run-tests.sh tests/blackbox -k health
QBASE_URL=http://host:port bash python-server/run-tests.sh   a server that is already running
QBASE_START_CMD='...' bash python-server/run-tests.sh        start another target (a command run in python-server/)
bash python-server/lint.sh                           ruff and mypy (strict); --fix lets ruff fix what it can
bash python-server/audit.sh                          known vulnerabilities in the locked dependencies
```

`run-tests.sh` runs pytest on Python 3.14 in Docker (`Dockerfile.test`), starts a throwaway PostgreSQL, and mounts the
host's Node, which runs the fake QAuth. `tests/conftest.py` starts the fake QAuth and the target and
restarts the target per `@pytest.mark.config(...)` group. `tests/helpers.py` ports `node-reference:server/test/helpers.ts`;
`tests/faults.py` is a proxy that makes the database refuse or hang. `tests/_spec/` holds the manifest and fixtures.
