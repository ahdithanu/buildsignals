"""Separate manually supplied property lists from saved deals and underwriting."""

import sqlalchemy as sa

from alembic import op

revision = "20261225_0001"
down_revision = "20261115_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "property_intake_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("author_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("address_key", sa.String(64), nullable=False),
        sa.Column("parcel_key", sa.String(64)),
        sa.Column("address", sa.String(500), nullable=False),
        sa.Column("city", sa.String(100), nullable=False),
        sa.Column("state", sa.String(2), nullable=False),
        sa.Column("zip_code", sa.String(20)),
        sa.Column("county", sa.String(100)),
        sa.Column("parcel_id", sa.String(100)),
        sa.Column("unit_count", sa.Integer()),
        sa.Column("owner_of_record", sa.String(255)),
        sa.Column("source_name", sa.String(255)),
        sa.Column("source_record_id", sa.String(255)),
        sa.Column("source_reference", sa.String(2048)),
        sa.Column("checked_date", sa.Date()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "unit_count IS NULL OR (unit_count >= 0 AND unit_count <= 1000000)",
            name="ck_property_intake_units",
        ),
        sa.UniqueConstraint("organization_id", "address_key", name="uq_property_intake_address"),
        sa.UniqueConstraint("organization_id", "parcel_key", name="uq_property_intake_parcel"),
    )
    op.create_index(
        "ix_property_intake_records_organization_id", "property_intake_records", ["organization_id"]
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE property_intake_records ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE property_intake_records FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON property_intake_records "
            "USING (organization_id = current_setting('app.current_org', true)) "
            "WITH CHECK (organization_id = current_setting('app.current_org', true))"
        )


def downgrade():
    op.drop_table("property_intake_records")
