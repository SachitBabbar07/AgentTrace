"""Add expiring, single-use owner invitations."""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "owner_invites",
        sa.Column("digest", sa.String(length=64), primary_key=True),
        sa.Column("expires_at", sa.Float(), nullable=False),
    )
    if op.get_context().dialect.name == "postgresql":
        # A managed database operator can issue invites without inheriting the app role.
        op.execute("GRANT INSERT ON TABLE owner_invites TO pg_database_owner")


def downgrade():
    op.drop_table("owner_invites")
