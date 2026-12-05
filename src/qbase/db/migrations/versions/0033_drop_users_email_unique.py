"""0033_drop_users_email_unique: the unique constraint on users.email, redundant beside the unique index on lower(email)
(users_email_lower_idx), which already refuses the same address in any case. Forward only."""

from qbase.db.migrate import apply_sql

# the number is the revision (alembic_version holds 32 characters, some tags are longer); the SQL file is the tag
revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    apply_sql("0033_drop_users_email_unique")


def downgrade() -> None:
    raise NotImplementedError("the migrations are forward only, as the Node server's were")
