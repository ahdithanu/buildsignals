"""Freeze private property decisions beside the unchanged current review projection."""

import sqlalchemy as sa

from alembic import op

revision = "20261229_0001"
down_revision = "20261225_0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "property_decision_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "organization_id",
            sa.String(36),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("property_id", sa.String(36), nullable=False),
        sa.Column("actor_id", sa.String(36), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("review_version", sa.Integer(), nullable=False),
        sa.Column("review_status", sa.String(16), nullable=False),
        sa.Column("acquisition_decision", sa.String(16)),
        sa.Column("rationale", sa.Text()),
        sa.Column("investment_thesis", sa.Text()),
        sa.Column("reason_codes_json", sa.Text(), nullable=False),
        sa.Column("supersedes_event_id", sa.String(36)),
        sa.Column("idempotency_key", sa.String(80), nullable=False),
        sa.Column("request_sha256", sa.String(64), nullable=False),
        sa.Column("capture_basis", sa.String(32), nullable=False),
        sa.Column("schema_version", sa.String(64), nullable=False),
        sa.Column("method", sa.String(64), nullable=False),
        sa.Column("evidence_fingerprint", sa.String(64), nullable=False),
        sa.Column("snapshot_sha256", sa.String(64), nullable=False),
        sa.Column("markdown_sha256", sa.String(64), nullable=False),
        sa.Column("snapshot_json", sa.Text(), nullable=False),
        sa.Column("snapshot_markdown", sa.Text(), nullable=False),
        sa.Column("review_json", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "property_id"],
            ["property_intake_records.organization_id", "property_intake_records.id"],
            ondelete="CASCADE",
            name="fk_property_decision_subject",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "property_id", "supersedes_event_id"],
            [
                "property_decision_events.organization_id",
                "property_decision_events.property_id",
                "property_decision_events.id",
            ],
            ondelete="CASCADE",
            name="fk_property_decision_supersedes",
        ),
        sa.UniqueConstraint(
            "organization_id", "property_id", "review_version", name="uq_property_decision_version"
        ),
        sa.UniqueConstraint(
            "organization_id", "property_id", "idempotency_key", name="uq_property_decision_request"
        ),
        sa.UniqueConstraint(
            "organization_id", "property_id", "id", name="uq_property_decision_identity"
        ),
        sa.CheckConstraint("review_version >= 1", name="ck_property_decision_version"),
        sa.CheckConstraint(
            "review_status IN ('unreviewed','saved','dismissed','follow_up')",
            name="ck_property_decision_status",
        ),
        sa.CheckConstraint(
            "acquisition_decision IS NULL OR acquisition_decision IN ('pursue','reject','monitor')",
            name="ck_property_decision_intent",
        ),
    )
    op.create_index(
        "ix_property_decision_events_organization_id",
        "property_decision_events",
        ["organization_id"],
    )
    op.create_index(
        "ix_property_decision_history",
        "property_decision_events",
        ["organization_id", "property_id", "review_version"],
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute("ALTER TABLE property_decision_events ENABLE ROW LEVEL SECURITY")
        op.execute("ALTER TABLE property_decision_events FORCE ROW LEVEL SECURITY")
        op.execute(
            "CREATE POLICY tenant_isolation ON property_decision_events USING (organization_id=current_setting('app.current_org', true)) WITH CHECK (organization_id=current_setting('app.current_org', true))"
        )
        op.execute("""CREATE FUNCTION prevent_property_decision_mutation() RETURNS trigger AS $$
            DECLARE parent_exists boolean;
            BEGIN
                IF TG_OP='DELETE' THEN
                    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %I.organizations WHERE id=$1)', TG_TABLE_SCHEMA)
                        INTO parent_exists USING OLD.organization_id;
                    IF NOT parent_exists THEN RETURN OLD; END IF;
                END IF;
                RAISE EXCEPTION 'Property decision history is immutable';
            END;
            $$ LANGUAGE plpgsql SET search_path=pg_catalog""")
        op.execute(
            "CREATE TRIGGER trg_property_decision_immutable BEFORE UPDATE OR DELETE ON property_decision_events FOR EACH ROW EXECUTE FUNCTION prevent_property_decision_mutation()"
        )
        op.execute(
            "CREATE TRIGGER trg_property_decision_no_truncate BEFORE TRUNCATE ON property_decision_events FOR EACH STATEMENT EXECUTE FUNCTION prevent_property_decision_mutation()"
        )
    elif op.get_bind().dialect.name == "sqlite":
        op.execute(
            "CREATE TRIGGER trg_property_decision_no_update BEFORE UPDATE ON property_decision_events BEGIN SELECT RAISE(ABORT, 'Property decision history is immutable'); END"
        )
        op.execute(
            "CREATE TRIGGER trg_property_decision_no_delete BEFORE DELETE ON property_decision_events WHEN EXISTS (SELECT 1 FROM organizations WHERE id=OLD.organization_id) BEGIN SELECT RAISE(ABORT, 'Property decision history is immutable'); END"
        )


def downgrade():
    # Application rollback retains history. Schema downgrade is for empty rehearsals only.
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        # Migration-only, owner-authorized DDL. The exclusive lock prevents a
        # writer racing the global empty check. Temporarily removing FORCE lets
        # a table-owning CI/migration role inspect ALL tenants without granting a
        # runtime bypass. Restore FORCE before either refusal or DROP; SQL errors
        # also roll back transactional DDL through Alembic.
        bind.exec_driver_sql("LOCK TABLE property_decision_events IN ACCESS EXCLUSIVE MODE")
        flags = bind.execute(
            sa.text(
                "SELECT relrowsecurity,relforcerowsecurity FROM pg_class WHERE oid='property_decision_events'::regclass"
            )
        ).one()
        if tuple(flags) != (True, True):
            raise RuntimeError("Decision history RLS configuration is not qualified")
        bind.exec_driver_sql("ALTER TABLE property_decision_events NO FORCE ROW LEVEL SECURITY")
        try:
            has_history = (
                bind.execute(sa.text("SELECT 1 FROM property_decision_events LIMIT 1")).first()
                is not None
            )
        finally:
            bind.exec_driver_sql("ALTER TABLE property_decision_events FORCE ROW LEVEL SECURITY")
    else:
        has_history = (
            bind.execute(sa.text("SELECT 1 FROM property_decision_events LIMIT 1")).first()
            is not None
        )
    if has_history:
        raise RuntimeError(
            "Decision history is nonempty; retain it and roll back application exposure"
        )
    op.drop_table("property_decision_events")
    if bind.dialect.name == "postgresql":
        op.execute("DROP FUNCTION prevent_property_decision_mutation()")
