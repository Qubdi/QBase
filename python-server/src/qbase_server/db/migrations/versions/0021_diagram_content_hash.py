"""0021_diagram_content_hash: the Node server's drizzle migration of the same name, applied as it is (forward only)."""

from qbase_server.db.migrate import apply_sql

# the number is the revision (alembic_version holds 32 characters, some tags are longer); the SQL file is the tag
revision = "0021"
down_revision = '0020'
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply_sql("0021_diagram_content_hash")


def downgrade() -> None:
    raise NotImplementedError("the migrations are forward only, as the Node server's were")
