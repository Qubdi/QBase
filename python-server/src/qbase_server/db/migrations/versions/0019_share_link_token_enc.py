"""0019_share_link_token_enc: the Node server's drizzle migration of the same name, applied as it is (forward only)."""

from qbase_server.db.migrate import apply_sql

# the number is the revision (alembic_version holds 32 characters, some tags are longer); the SQL file is the tag
revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply_sql("0019_share_link_token_enc")


def downgrade() -> None:
    raise NotImplementedError("the migrations are forward only, as the Node server's were")
