"""Explicit acquisition intent is independent of saving a research property."""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

AcquisitionDecision = Literal["pursue", "reject", "monitor"]
DecisionReason = Literal[
    "criteria_fit",
    "criteria_mismatch",
    "evidence_gap",
    "conflicting_evidence",
    "supply_risk",
    "portfolio_fit",
    "pricing",
    "other",
]


class DecisionCapture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: str = Field(pattern=r"^[A-Za-z0-9_-]{16,80}$")
    expected_basis_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    acquisition_decision: AcquisitionDecision | None = None
    rationale: str | None = Field(None, max_length=2000)
    investment_thesis: str | None = Field(None, max_length=5000)
    reason_codes: list[DecisionReason] = Field(default_factory=list, max_length=8)
    supersedes_event_id: str | None = None

    @field_validator("idempotency_key")
    @classmethod
    def reserve_legacy_namespace(cls, value):
        if value.startswith("legacy-version-"):
            raise ValueError("This request key prefix is reserved for legacy review capture")
        return value

    @field_validator("rationale", "investment_thesis", mode="before")
    @classmethod
    def text(cls, value):
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("Decision text cannot contain NUL")
            return value.strip() or None
        return value

    @field_validator("reason_codes")
    @classmethod
    def unique_reasons(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Decision reason codes must be unique")
        return value

    @field_validator("supersedes_event_id")
    @classmethod
    def event_uuid(cls, value):
        if value is not None and str(UUID(value)) != value:
            raise ValueError("Use a canonical decision event UUID")
        return value


class PropertyDecisionSummary(BaseModel):
    id: str
    property_id: str
    actor_id: str
    recorded_at: datetime
    review_version: int
    review_status: str
    acquisition_decision: AcquisitionDecision | None
    rationale: str | None
    investment_thesis: str | None
    reason_codes: list[DecisionReason]
    supersedes_event_id: str | None
    capture_basis: str
    schema_version: str
    method: str
    evidence_fingerprint: str
    snapshot_sha256: str
    markdown_sha256: str

    @field_validator("recorded_at")
    @classmethod
    def utc_timestamp(cls, value):
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )


class PropertyDecisionHistory(BaseModel):
    items: list[PropertyDecisionSummary]
    has_more: bool
    limit: int
    offset: int
    next_offset: int | None
