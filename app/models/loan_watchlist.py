"""Research records deliberately independent of deal underwriting."""

from uuid import uuid4

from sqlalchemy import JSON, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base
from app.models.mixins import OrgMixin


class WatchlistLoan(OrgMixin, Base):
    __tablename__ = "watchlist_loans"
    __table_args__ = (UniqueConstraint("organization_id", "identity_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    identity_key: Mapped[str] = mapped_column(String(64), nullable=False)
    record: Mapped[dict] = mapped_column(JSON, nullable=False)
