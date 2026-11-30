"""Alembic environment: runs on the connection the caller hands over (db/migrate.py), in one transaction."""

from alembic import context

config = context.config
connection = config.attributes.get("connection")
if connection is None:
    raise RuntimeError("run the migrations through qbase_server.db.migrate.run_migrations")

context.configure(
    connection=connection,
    target_metadata=None,
    transaction_per_migration=False,
    version_table="alembic_version",
)
with context.begin_transaction():
    context.run_migrations()
