"""Public property-intake contracts; no underwriting or verification claims."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class IntakeProperty(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    address: str = Field(min_length=1, max_length=500)
    city: str = Field(min_length=1, max_length=100)
    state: str = Field(pattern=r"^[A-Z]{2}$")
    zip_code: str | None = Field(None, max_length=20)
    county: str | None = Field(None, max_length=100)
    parcel_id: str | None = Field(None, max_length=100)
    unit_count: int | None = Field(None, ge=0, le=1_000_000)
    owner_of_record: str | None = Field(None, max_length=255)
    source_name: str | None = Field(None, max_length=255)
    source_record_id: str | None = Field(None, max_length=255)
    source_reference: str | None = Field(None, max_length=2048)
    checked_date: date | None = None


class IntakePropertyResponse(IntakeProperty):
    id: str
    created_at: datetime
    evidence_status: Literal["unreviewed"] = "unreviewed"
    independently_verified: Literal[False] = False


class IntakeRow(BaseModel):
    row_number: int
    status: Literal["new", "duplicate", "conflict", "invalid"]
    messages: list[str]
    property: IntakeProperty | None = None
    existing_property_id: str | None = None


class IntakeSummary(BaseModel):
    new: int = 0
    duplicate: int = 0
    conflict: int = 0
    invalid: int = 0


class IntakePreview(BaseModel):
    file_sha256: str
    preview_fingerprint: str
    rows: list[IntakeRow]
    summary: IntakeSummary


class IntakeCommit(IntakePreview):
    imported: int


class IntakeList(BaseModel):
    items: list[IntakePropertyResponse]
    has_more: bool = False
    limit: int = 100
    offset: int = 0
    next_offset: int | None = None
