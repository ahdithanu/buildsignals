"""Research fit compares stated criteria, never a deal grade."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.property_intake import IntakePropertyResponse
from app.services.property_intake import STATES


class PropertyBuyBoxCriteria(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)
    name: str = Field(min_length=1, max_length=120)
    state: str | None = Field(None, max_length=2)
    county: str | None = Field(None, max_length=100)
    min_units: int | None = Field(None, strict=True, ge=0, le=1_000_000)
    max_units: int | None = Field(None, strict=True, ge=0, le=1_000_000)

    @field_validator("name", "county", mode="before")
    @classmethod
    def normalize_text(cls, value, info):
        if isinstance(value, str):
            value = " ".join(value.split())
            if not value and info.field_name == "county":
                return None
        return value

    @field_validator("state", mode="before")
    @classmethod
    def normalize_state(cls, value):
        if isinstance(value, str):
            value = value.strip().upper() or None
        if value is not None and (not isinstance(value, str) or value not in STATES):
            raise ValueError("Choose a US two-letter state or territory code")
        return value

    @model_validator(mode="after")
    def consistent_criteria(self):
        if self.county is not None and self.state is None:
            raise ValueError("County requires a state")
        if (
            self.min_units is not None
            and self.max_units is not None
            and self.min_units > self.max_units
        ):
            raise ValueError("Minimum units cannot exceed maximum units")
        if self.state is None and self.min_units is None and self.max_units is None:
            raise ValueError("Choose at least one geography or unit-count criterion")
        return self


class PropertyBuyBoxSave(PropertyBuyBoxCriteria):
    expected_version: int = Field(strict=True, ge=0, le=2_147_483_646)


class PropertyBuyBoxResponse(PropertyBuyBoxCriteria):
    id: str
    version: int
    created_at: datetime
    updated_at: datetime

    @field_validator("created_at", "updated_at")
    @classmethod
    def utc_timestamp(cls, value):
        # SQLite drops timezone markers from UTC DateTime columns on reload.
        # Preserve the server's UTC contract for both save and subsequent reads.
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )


class PropertyBuyBoxEnvelope(BaseModel):
    buy_box: PropertyBuyBoxResponse | None


class PropertyFitCheck(BaseModel):
    criterion: Literal["state", "county", "unit_count"]
    status: Literal["match", "excluded", "unknown", "not_applied"]
    explanation: str
    actual: str | int | None
    expected: str


class PropertyFit(BaseModel):
    status: Literal["fit", "excluded", "unknown", "not_configured"]
    checks: list[PropertyFitCheck]
    buy_box_id: str | None
    buy_box_version: int | None
    method: Literal["property-buy-box-v1"] = "property-buy-box-v1"


class PropertyFitItem(BaseModel):
    property: IntakePropertyResponse
    fit: PropertyFit


class PropertyFitList(PropertyBuyBoxEnvelope):
    items: list[PropertyFitItem]
    has_more: bool
    limit: int
    offset: int
    next_offset: int | None
