"""Manually supplied research properties, deliberately separate from deals."""

from datetime import date, datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import OrgMixin


class PropertyIntakeRecord(OrgMixin, Base):
    __tablename__ = "property_intake_records"
    __table_args__ = (
        Index("uq_property_intake_org_id_id", "organization_id", "id", unique=True),
        CheckConstraint(
            "unit_count IS NULL OR (unit_count >= 0 AND unit_count <= 1000000)",
            name="ck_property_intake_units",
        ),
        UniqueConstraint("organization_id", "address_key", name="uq_property_intake_address"),
        UniqueConstraint("organization_id", "parcel_key", name="uq_property_intake_parcel"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    author_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    address_key: Mapped[str] = mapped_column(String(64), nullable=False)
    parcel_key: Mapped[str | None] = mapped_column(String(64))
    address: Mapped[str] = mapped_column(String(500), nullable=False)
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(2), nullable=False)
    zip_code: Mapped[str | None] = mapped_column(String(20))
    county: Mapped[str | None] = mapped_column(String(100))
    parcel_id: Mapped[str | None] = mapped_column(String(100))
    unit_count: Mapped[int | None] = mapped_column(Integer)
    owner_of_record: Mapped[str | None] = mapped_column(String(255))
    source_name: Mapped[str | None] = mapped_column(String(255))
    source_record_id: Mapped[str | None] = mapped_column(String(255))
    source_reference: Mapped[str | None] = mapped_column(String(2048))
    checked_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
