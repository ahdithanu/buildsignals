"""Workspace review decisions; independent of property facts and underwriting."""

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import OrgMixin


class PropertyReview(OrgMixin, Base):
    __tablename__ = "property_reviews"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "property_id"],
            ["property_intake_records.organization_id", "property_intake_records.id"],
            ondelete="CASCADE",
            name="fk_property_review_tenant_property",
        ),
        UniqueConstraint("organization_id", "property_id", name="uq_property_review_subject"),
        CheckConstraint(
            "status IN ('unreviewed','saved','dismissed','follow_up')",
            name="ck_property_review_status",
        ),
        CheckConstraint(
            "version >= 1 AND version <= 2147483647", name="ck_property_review_version"
        ),
        CheckConstraint(
            "follow_up_date IS NULL OR status = 'follow_up'", name="ck_property_review_follow_up"
        ),
        CheckConstraint("note IS NULL OR length(note) <= 1000", name="ck_property_review_note"),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    property_id: Mapped[str] = mapped_column(String(36), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    note: Mapped[str | None] = mapped_column(String(1000))
    follow_up_date: Mapped[date | None] = mapped_column(Date)
    updated_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
