"""Research-list criteria, separate from deal buy boxes and underwriting."""

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import OrgMixin


class PropertyBuyBox(OrgMixin, Base):
    __tablename__ = "property_buy_boxes"
    __table_args__ = (
        UniqueConstraint("organization_id", name="uq_property_buy_box_organization"),
        CheckConstraint("length(trim(name)) > 0", name="ck_property_buy_box_name"),
        CheckConstraint("version >= 1", name="ck_property_buy_box_version"),
        CheckConstraint(
            "county IS NULL OR state IS NOT NULL", name="ck_property_buy_box_county_state"
        ),
        CheckConstraint(
            "min_units IS NULL OR (min_units >= 0 AND min_units <= 1000000)",
            name="ck_property_buy_box_min_units",
        ),
        CheckConstraint(
            "max_units IS NULL OR (max_units >= 0 AND max_units <= 1000000)",
            name="ck_property_buy_box_max_units",
        ),
        CheckConstraint(
            "min_units IS NULL OR max_units IS NULL OR min_units <= max_units",
            name="ck_property_buy_box_range",
        ),
        CheckConstraint(
            "state IS NOT NULL OR min_units IS NOT NULL OR max_units IS NOT NULL",
            name="ck_property_buy_box_criterion",
        ),
    )
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    state: Mapped[str | None] = mapped_column(String(2))
    county: Mapped[str | None] = mapped_column(String(100))
    min_units: Mapped[int | None] = mapped_column(Integer)
    max_units: Mapped[int | None] = mapped_column(Integer)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    updated_by: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc)
    )
