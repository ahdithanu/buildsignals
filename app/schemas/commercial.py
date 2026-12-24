"""Explicit public contract for a conservative retained-evidence projection."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class CommercialCompany(BaseModel):
    id: str
    key: str
    name: str


class CommercialEvent(BaseModel):
    id: str
    company_id: str
    company_name: str
    category: str | None
    event_type: Literal["building_permit"]
    development_status: str | None
    verification_status: Literal["inferred", "unverified"]
    confidence: float = Field(ge=0, le=1)
    address: str | None
    state: str | None
    city: str | None
    latitude: float | None
    longitude: float | None
    source_url: str | None
    source_record_id: str
    source_id: str
    observed_at: datetime
    description: str | None
    opening_date: None = None
    investment_value: None = None
    source_publication_date: None = None
    historical_known_then: Literal[False] = False
    limitations: list[str]


class CommercialEventPage(BaseModel):
    items: list[CommercialEvent]
    has_more: bool
    predictive_status: Literal["unvalidated"]
    projection: Literal["current_permit_company_matches"]


class CommercialRevision(BaseModel):
    id: str
    event_type: str
    status: str | None
    occurred_at: datetime
    observed_at: datetime
    source_record_id: str


class CommercialEventDetail(CommercialEvent):
    revisions: list[CommercialRevision]
    revisions_truncated: bool
    revision_semantics: str
