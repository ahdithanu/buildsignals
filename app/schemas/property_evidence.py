"""Evidence is analyst-provided research, not verified property truth."""

import re
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.property_buy_box import PropertyBuyBoxResponse, PropertyFit
from app.schemas.property_intake import IntakePropertyResponse
from app.services.property_intake import STATES

FactKey = Literal[
    "address", "city", "state", "zip_code", "county", "parcel_id", "unit_count", "owner_of_record"
]
FACT_LABELS = {
    "address": "Property address",
    "city": "City",
    "state": "State",
    "zip_code": "ZIP code",
    "county": "County",
    "parcel_id": "Parcel ID",
    "unit_count": "Unit count",
    "owner_of_record": "Owner of record",
}
LIMITS = {
    "address": 500,
    "city": 100,
    "state": 2,
    "zip_code": 20,
    "county": 100,
    "parcel_id": 100,
    "owner_of_record": 255,
}


class EvidenceClaimCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fact_key: FactKey
    value: str | int
    source_name: str | None = Field(None, max_length=255)
    source_reference: str | None = Field(None, max_length=2048)
    checked_date: date | None = None
    as_of_date: date | None = None
    note: str | None = Field(None, max_length=1000)
    property_match: Literal["unconfirmed", "analyst_asserted"] = "unconfirmed"

    @field_validator("value", mode="before")
    @classmethod
    def scalar_only(cls, value):
        if type(value) not in (str, int):
            raise ValueError("Claim value must be text, or a whole number for unit_count")
        return value

    @field_validator("source_name", "source_reference", "note", mode="before")
    @classmethod
    def optional_text(cls, value):
        if isinstance(value, str):
            if "\x00" in value:
                raise ValueError("NUL characters are not supported")
            return value.strip() or None
        return value

    @field_validator("checked_date", "as_of_date", mode="before")
    @classmethod
    def date_only(cls, value):
        if value is None:
            return None
        if type(value) is date:
            return value
        if type(value) is not str or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use a date-only YYYY-MM-DD value")
        return value

    @model_validator(mode="after")
    def validate_fact(self):
        if self.fact_key == "unit_count":
            if type(self.value) is not int or not 0 <= self.value <= 1_000_000:
                raise ValueError("unit_count must be a whole number from 0 to 1000000")
        else:
            if type(self.value) is not str:
                raise ValueError("This fact requires a text value")
            value = " ".join(self.value.split())
            if not value or "\x00" in value or len(value) > LIMITS[self.fact_key]:
                raise ValueError("Fact text is blank, unsupported or too long")
            if self.fact_key == "state":
                value = value.upper()
                if value not in STATES:
                    raise ValueError("State must be a US two-letter code")
            self.value = value
        today = datetime.now(timezone.utc).date()
        if any(value and value > today for value in (self.checked_date, self.as_of_date)):
            raise ValueError("Checked/as-of dates cannot be in the future")
        return self


class EvidenceWithdrawal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def reason_text(cls, value):
        value = value.strip()
        if not value or "\x00" in value:
            raise ValueError("Provide a nonblank withdrawal reason")
        return value


class EvidenceClaimResponse(BaseModel):
    id: str
    origin: Literal["csv_import", "manual"]
    fact_key: FactKey
    value: str | int
    source_name: str | None = None
    source_reference: str | None = None
    checked_date: date | None = None
    as_of_date: date | None = None
    note: str | None = None
    property_match: Literal["unconfirmed", "analyst_asserted"]
    created_at: datetime
    created_by: str | None = None
    withdrawn_at: datetime | None = None
    withdrawn_by: str | None = None
    withdrawal_reason: str | None = None
    independently_verified: Literal[False] = False
    warnings: list[str]

    @field_validator("created_at", "withdrawn_at")
    @classmethod
    def utc_date(cls, value):
        if value is None:
            return value
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )


class EvidenceClaimResult(BaseModel):
    claim: EvidenceClaimResponse
    created: bool


class EvidenceWithdrawalResult(BaseModel):
    claim: EvidenceClaimResponse
    changed: bool


class EvidenceValueGroup(BaseModel):
    value: str | int
    claim_ids: list[str]


class EvidenceFact(BaseModel):
    fact_key: FactKey
    label: str
    status: Literal["recorded", "missing", "conflict", "incomplete"]
    values: list[EvidenceValueGroup]
    warnings: list[str]


class EvidenceSummary(BaseModel):
    missing_fact_keys: list[str]
    conflicting_fact_keys: list[str]
    unconfirmed_fact_keys: list[str]
    recheck_due_claim_ids: list[str]
    active_claim_count: int
    withdrawn_claim_count: int


class EvidenceCoverageItem(BaseModel):
    status: Literal["not_connected"] = "not_connected"
    explanation: str


class EvidenceCoverage(BaseModel):
    development: EvidenceCoverageItem
    financing: EvidenceCoverageItem


class PropertyEvidenceView(BaseModel):
    property: IntakePropertyResponse
    buy_box: PropertyBuyBoxResponse | None
    recorded_fit: PropertyFit
    facts: list[EvidenceFact]
    claims: list[EvidenceClaimResponse]
    summary: EvidenceSummary
    coverage: EvidenceCoverage
    coverage_complete: bool
    as_of_date: date
    recheck_after_days: Literal[90] = 90
    method: Literal["property-evidence-v1"] = "property-evidence-v1"
    read_contract: Literal["postgresql_repeatable_read_read_only", "sqlite_snapshot_read", "transaction_locked_decision_capture"]
    snapshot_fingerprint: str
