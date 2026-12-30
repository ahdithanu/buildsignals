"""Append-only tenant-private decisions, separate from the current review row."""

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    event,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import OrgMixin


class PropertyDecisionEvent(OrgMixin, Base):
    __tablename__ = "property_decision_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "property_id"],
            ["property_intake_records.organization_id", "property_intake_records.id"],
            ondelete="CASCADE",
            name="fk_property_decision_subject",
        ),
        UniqueConstraint(
            "organization_id", "property_id", "review_version", name="uq_property_decision_version"
        ),
        UniqueConstraint(
            "organization_id", "property_id", "idempotency_key", name="uq_property_decision_request"
        ),
        UniqueConstraint(
            "organization_id", "property_id", "id", name="uq_property_decision_identity"
        ),
        ForeignKeyConstraint(
            ["organization_id", "property_id", "supersedes_event_id"],
            [
                "property_decision_events.organization_id",
                "property_decision_events.property_id",
                "property_decision_events.id",
            ],
            ondelete="CASCADE",
            name="fk_property_decision_supersedes",
        ),
        CheckConstraint("review_version >= 1", name="ck_property_decision_version"),
        CheckConstraint(
            "review_status IN ('unreviewed','saved','dismissed','follow_up')",
            name="ck_property_decision_status",
        ),
        CheckConstraint(
            "acquisition_decision IS NULL OR acquisition_decision IN ('pursue','reject','monitor')",
            name="ck_property_decision_intent",
        ),
        Index("ix_property_decision_history", "organization_id", "property_id", "review_version"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    property_id: Mapped[str] = mapped_column(String(36), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(36), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    review_version: Mapped[int] = mapped_column(Integer, nullable=False)
    review_status: Mapped[str] = mapped_column(String(16), nullable=False)
    acquisition_decision: Mapped[str | None] = mapped_column(String(16))
    rationale: Mapped[str | None] = mapped_column(Text)
    investment_thesis: Mapped[str | None] = mapped_column(Text)
    reason_codes_json: Mapped[str] = mapped_column(Text, nullable=False)
    supersedes_event_id: Mapped[str | None] = mapped_column(String(36))
    idempotency_key: Mapped[str] = mapped_column(String(80), nullable=False)
    request_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    capture_basis: Mapped[str] = mapped_column(String(32), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(64), nullable=False)
    method: Mapped[str] = mapped_column(String(64), nullable=False)
    evidence_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    markdown_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    snapshot_json: Mapped[str] = mapped_column(Text, nullable=False)
    snapshot_markdown: Mapped[str] = mapped_column(Text, nullable=False)
    review_json: Mapped[str] = mapped_column(Text, nullable=False)


@event.listens_for(PropertyDecisionEvent, "before_update")
@event.listens_for(PropertyDecisionEvent, "before_delete")
def prevent_decision_mutation(*_args):
    raise ValueError("Property decision history is immutable")


# Protect direct/Core writes in create_all test databases as well as migrations.
@event.listens_for(PropertyDecisionEvent.__table__, "after_create")
def immutable_database_guards(_target, connection, **_kw):
    if connection.dialect.name == "sqlite":
        for operation in ("UPDATE", "DELETE"):
            connection.exec_driver_sql(
                f"CREATE TRIGGER IF NOT EXISTS trg_property_decision_no_{operation.lower()} "
                f"BEFORE {operation} ON property_decision_events "
                + (
                    "WHEN EXISTS (SELECT 1 FROM organizations WHERE id=OLD.organization_id) "
                    if operation == "DELETE"
                    else ""
                )
                + "BEGIN "
                "SELECT RAISE(ABORT, 'Property decision history is immutable'); END"
            )
    elif connection.dialect.name == "postgresql":
        # create_all users receive the same guards as the frozen migration.
        connection.execute(text("ALTER TABLE property_decision_events ENABLE ROW LEVEL SECURITY"))
        connection.execute(text("ALTER TABLE property_decision_events FORCE ROW LEVEL SECURITY"))
        connection.execute(
            text(
                "CREATE POLICY tenant_isolation ON property_decision_events USING (organization_id=current_setting('app.current_org', true)) WITH CHECK (organization_id=current_setting('app.current_org', true))"
            )
        )
        connection.execute(
            text("""CREATE FUNCTION prevent_property_decision_mutation() RETURNS trigger AS $$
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
        )
        connection.execute(
            text(
                "CREATE TRIGGER trg_property_decision_immutable BEFORE UPDATE OR DELETE ON property_decision_events FOR EACH ROW EXECUTE FUNCTION prevent_property_decision_mutation()"
            )
        )
        connection.execute(
            text(
                "CREATE TRIGGER trg_property_decision_no_truncate BEFORE TRUNCATE ON property_decision_events FOR EACH STATEMENT EXECUTE FUNCTION prevent_property_decision_mutation()"
            )
        )
