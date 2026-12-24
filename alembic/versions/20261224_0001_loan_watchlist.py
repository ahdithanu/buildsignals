"""Independent research loan watchlist."""

import sqlalchemy as sa

from alembic import op

revision = "20261224_0001"
down_revision = "20261115_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "watchlist_loans",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("identity_key", sa.String(64), nullable=False),
        sa.Column("record", sa.JSON(), nullable=False),
        sa.UniqueConstraint("organization_id", "identity_key"),
    )
    op.create_index("ix_watchlist_loans_organization_id", "watchlist_loans", ["organization_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE watchlist_loans ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE watchlist_loans FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY watchlist_tenant ON watchlist_loans USING (organization_id = current_setting('app.current_org', true)) WITH CHECK (organization_id = current_setting('app.current_org', true))"
        )


def downgrade():
    op.drop_table("watchlist_loans")
