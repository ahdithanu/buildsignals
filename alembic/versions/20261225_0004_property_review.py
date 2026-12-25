"""Separate current property review decisions from evidence and underwriting."""

import sqlalchemy as sa

from alembic import op

revision = "20261225_0004"
down_revision = "20261225_0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "property_reviews",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("property_id", sa.String(36), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("note", sa.String(1000)),
        sa.Column("follow_up_date", sa.Date()),
        sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "property_id"],
            ["property_intake_records.organization_id", "property_intake_records.id"],
            ondelete="CASCADE",
            name="fk_property_review_tenant_property",
        ),
        sa.UniqueConstraint("organization_id", "property_id", name="uq_property_review_subject"),
        sa.CheckConstraint(
            "status IN ('unreviewed','saved','dismissed','follow_up')",
            name="ck_property_review_status",
        ),
        sa.CheckConstraint(
            "version >= 1 AND version <= 2147483647", name="ck_property_review_version"
        ),
        sa.CheckConstraint(
            "follow_up_date IS NULL OR status = 'follow_up'", name="ck_property_review_follow_up"
        ),
        sa.CheckConstraint("note IS NULL OR length(note) <= 1000", name="ck_property_review_note"),
    )
    op.create_index("ix_property_reviews_organization_id", "property_reviews", ["organization_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE property_reviews ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE property_reviews FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON property_reviews USING (organization_id=current_setting('app.current_org', true)) WITH CHECK (organization_id=current_setting('app.current_org', true))"
        )


def downgrade():
    op.drop_table("property_reviews")
