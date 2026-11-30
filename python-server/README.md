# python-server

The Python rewrite of the QBase backend (plan in `docs/rewrite-decisions.md`). Today it holds only the test harness and
the spec; the server comes in step 2.

```
bash python-server/run-tests.sh                      all spec tests against the Node server
bash python-server/run-tests.sh tests/blackbox -k health
QBASE_URL=http://host:port bash python-server/run-tests.sh   a server that is already running
QBASE_START_CMD='uv run uvicorn ...' ...             start another target (the Python server later)
```

`run-tests.sh` runs pytest on Python 3.14 in Docker (`Dockerfile.test`), starts a throwaway PostgreSQL, and mounts the
host's Node because the target is the Node server for now. `tests/conftest.py` starts the fake QAuth and the target and
restarts the target per `@pytest.mark.config(...)` group. `tests/helpers.py` ports `server/test/helpers.ts`;
`tests/faults.py` is a proxy that makes the database refuse or hang. `tests/_spec/` holds the manifest and fixtures.
