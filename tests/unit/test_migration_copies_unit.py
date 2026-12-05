"""The migration SQL kept for the tests (tests/_spec/drizzle) is a copy of the one the server runs
(src/qbase/db/migrations/sql). They must not drift apart."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS_COPY = ROOT / "tests" / "_spec" / "drizzle"
SERVER_COPY = ROOT / "src" / "qbase" / "db" / "migrations" / "sql"


def files_of(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file() and p.name != "README.md"}


def test_the_test_copy_of_the_migrations_equals_the_servers() -> None:
    assert files_of(TESTS_COPY) == files_of(SERVER_COPY)
