"""Alembic environment: runs on the connection the caller hands over (db/migrate.py), in one transaction. There is no
autogenerate (target_metadata is None on purpose): each revision applies a hand-written SQL file, and
tests/migrations/schema_models.py is checked against the migrated database by test_schema_equality."""

from alembic import context

config = context.config
connection = config.attributes.get("connection")
if connection is None:
    raise RuntimeError("run the migrations through qbase.db.migrate.run_migrations")

context.configure(
    connection=connection,
    target_metadata=None,
    transaction_per_migration=False,
    version_table="alembic_version",
)
with context.begin_transaction():
    context.run_migrations()
