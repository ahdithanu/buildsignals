"""Save tenant-scoped research-property criteria without changing deal buy boxes."""

import sqlalchemy as sa

from alembic import op

revision = "20261225_0002"
down_revision = "20261225_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "property_buy_boxes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("state", sa.String(2)),
        sa.Column("county", sa.String(100)),
        sa.Column("min_units", sa.Integer()),
        sa.Column("max_units", sa.Integer()),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("updated_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("organization_id", name="uq_property_buy_box_organization"),
        sa.CheckConstraint("length(trim(name)) > 0", name="ck_property_buy_box_name"),
        sa.CheckConstraint("version >= 1", name="ck_property_buy_box_version"),
        sa.CheckConstraint(
            "county IS NULL OR state IS NOT NULL", name="ck_property_buy_box_county_state"
        ),
        sa.CheckConstraint(
            "min_units IS NULL OR (min_units >= 0 AND min_units <= 1000000)",
            name="ck_property_buy_box_min_units",
        ),
        sa.CheckConstraint(
            "max_units IS NULL OR (max_units >= 0 AND max_units <= 1000000)",
            name="ck_property_buy_box_max_units",
        ),
        sa.CheckConstraint(
            "min_units IS NULL OR max_units IS NULL OR min_units <= max_units",
            name="ck_property_buy_box_range",
        ),
        sa.CheckConstraint(
            "state IS NOT NULL OR min_units IS NOT NULL OR max_units IS NOT NULL",
            name="ck_property_buy_box_criterion",
        ),
    )
    op.create_index(
        "ix_property_buy_boxes_organization_id", "property_buy_boxes", ["organization_id"]
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE property_buy_boxes ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE property_buy_boxes FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON property_buy_boxes USING (organization_id = current_setting('app.current_org', true)) WITH CHECK (organization_id = current_setting('app.current_org', true))"
        )


def downgrade():
    op.drop_table("property_buy_boxes")
