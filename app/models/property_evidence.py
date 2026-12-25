"""Retained research assertions; never overwrite imported property facts."""

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import OrgMixin


class PropertyEvidenceClaim(OrgMixin, Base):
    __tablename__ = "property_evidence_claims"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "property_id"],
            ["property_intake_records.organization_id", "property_intake_records.id"],
            ondelete="CASCADE",
            name="fk_property_evidence_tenant_property",
        ),
        UniqueConstraint(
            "organization_id", "property_id", "content_sha256", name="uq_property_evidence_content"
        ),
        CheckConstraint(
            "fact_key IN ('address','city','state','zip_code','county','parcel_id','unit_count','owner_of_record')",
            name="ck_property_evidence_fact",
        ),
        CheckConstraint(
            "property_match IN ('unconfirmed','analyst_asserted')",
            name="ck_property_evidence_match",
        ),
        CheckConstraint(
            "(withdrawn_at IS NULL AND withdrawal_reason IS NULL) OR (withdrawn_at IS NOT NULL AND withdrawal_reason IS NOT NULL AND length(trim(withdrawal_reason)) > 0)",
            name="ck_property_evidence_withdrawal",
        ),
        Index("ix_property_evidence_subject", "organization_id", "property_id", "created_at", "id"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    property_id: Mapped[str] = mapped_column(String(36), nullable=False)
    fact_key: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[str | int] = mapped_column(JSON, nullable=False)
    source_name: Mapped[str | None] = mapped_column(String(255))
    source_reference: Mapped[str | None] = mapped_column(String(2048))
    checked_date: Mapped[date | None] = mapped_column(Date)
    as_of_date: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str | None] = mapped_column(String(1000))
    property_match: Mapped[str] = mapped_column(String(32), nullable=False, default="unconfirmed")
    content_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    withdrawn_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    withdrawal_reason: Mapped[str | None] = mapped_column(String(1000))
