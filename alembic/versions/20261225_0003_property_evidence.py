"""Retain manual property evidence with a same-tenant parent relationship."""

import sqlalchemy as sa

from alembic import op

revision = "20261225_0003"
down_revision = "20261225_0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "uq_property_intake_org_id_id",
        "property_intake_records",
        ["organization_id", "id"],
        unique=True,
    )
    op.create_table(
        "property_evidence_claims",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("property_id", sa.String(36), nullable=False),
        sa.Column("fact_key", sa.String(32), nullable=False),
        sa.Column("value", sa.JSON(), nullable=False),
        sa.Column("source_name", sa.String(255)),
        sa.Column("source_reference", sa.String(2048)),
        sa.Column("checked_date", sa.Date()),
        sa.Column("as_of_date", sa.Date()),
        sa.Column("note", sa.String(1000)),
        sa.Column("property_match", sa.String(32), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
        sa.Column("withdrawn_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("withdrawal_reason", sa.String(1000)),
        sa.ForeignKeyConstraint(
            ["organization_id", "property_id"],
            ["property_intake_records.organization_id", "property_intake_records.id"],
            ondelete="CASCADE",
            name="fk_property_evidence_tenant_property",
        ),
        sa.UniqueConstraint(
            "organization_id", "property_id", "content_sha256", name="uq_property_evidence_content"
        ),
        sa.CheckConstraint(
            "fact_key IN ('address','city','state','zip_code','county','parcel_id','unit_count','owner_of_record')",
            name="ck_property_evidence_fact",
        ),
        sa.CheckConstraint(
            "property_match IN ('unconfirmed','analyst_asserted')",
            name="ck_property_evidence_match",
        ),
        sa.CheckConstraint(
            "(withdrawn_at IS NULL AND withdrawal_reason IS NULL) OR (withdrawn_at IS NOT NULL AND withdrawal_reason IS NOT NULL AND length(trim(withdrawal_reason)) > 0)",
            name="ck_property_evidence_withdrawal",
        ),
    )
    op.create_index(
        "ix_property_evidence_claims_organization_id",
        "property_evidence_claims",
        ["organization_id"],
    )
    op.create_index(
        "ix_property_evidence_subject",
        "property_evidence_claims",
        ["organization_id", "property_id", "created_at", "id"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE property_evidence_claims ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE property_evidence_claims FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON property_evidence_claims USING (organization_id=current_setting('app.current_org', true)) WITH CHECK (organization_id=current_setting('app.current_org', true))"
        )


def downgrade():
    op.drop_table("property_evidence_claims")
    op.drop_index("uq_property_intake_org_id_id", table_name="property_intake_records")
