"""Port of node-reference:server/test/health.test.ts (3 cases), black-box.

Node's test builds the app with a stub database that answers, fails, or never answers. Over HTTP the same three
situations are made with a proxy in front of PostgreSQL (tests/faults.py): the target keeps running while the
database goes away or hangs.
"""

from __future__ import annotations

import time
from urllib.parse import urlsplit, urlunsplit

import httpx
import pytest

from conftest import pg_url
from faults import FaultProxy


@pytest.fixture(scope="module")
def proxy(database_url) -> FaultProxy:
    parts = urlsplit(database_url)
    p = FaultProxy(parts.hostname or "127.0.0.1", parts.port or 5432)
    yield p
    p.close()


@pytest.fixture
def proxied_target(proxy, start_target):
    """A target whose database is reached through the proxy; the proxy is healthy again afterwards."""
    parts = urlsplit(pg_url("qbase_spec"))
    url = urlunsplit(parts._replace(netloc=f"{parts.netloc.rsplit('@', 1)[0]}@127.0.0.1:{proxy.port}"))
    proxy.set_mode("ok")
    try:
        with start_target(DATABASE_URL=url) as t:
            yield t
    finally:
        proxy.set_mode("ok")


def test_answers_ok_when_the_database_does(session):
    res = httpx.get(f"{session.base_url}/health")
    assert res.status_code == 200
    assert res.json() == {"ok": True}


def test_answers_503_when_the_database_fails(proxy, proxied_target):
    assert httpx.get(f"{proxied_target.base_url}/health").status_code == 200
    proxy.set_mode("refuse")
    res = httpx.get(f"{proxied_target.base_url}/health")
    assert res.status_code == 503
    assert res.json() == {"ok": False}


def test_answers_503_when_the_database_does_not_answer_in_time(proxy, proxied_target):
    assert httpx.get(f"{proxied_target.base_url}/health").status_code == 200
    proxy.set_mode("hang")
    started = time.monotonic()
    res = httpx.get(f"{proxied_target.base_url}/health", timeout=10)
    assert res.status_code == 503
    assert res.json() == {"ok": False}
    assert time.monotonic() - started < 4
