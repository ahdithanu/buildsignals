"""Review choices are workflow labels, never verification or investment grades."""

import re
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.property_decision import DecisionCapture
from app.schemas.property_intake import IntakePropertyResponse

ReviewStatus = Literal["unreviewed", "saved", "dismissed", "follow_up"]
ReviewFilter = Literal["all", "unreviewed", "saved", "dismissed", "follow_up"]


class PropertyReviewSave(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: ReviewStatus
    expected_version: int = Field(strict=True, ge=0, le=2_147_483_646)
    note: str | None = Field(None, max_length=1000)
    follow_up_date: date | None = None
    decision_capture: DecisionCapture | None = None

    @field_validator("note", mode="before")
    @classmethod
    def trim_note(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Notes cannot contain NUL characters")
        return value.strip() or None if isinstance(value, str) else value

    @field_validator("follow_up_date", mode="before")
    @classmethod
    def date_only(cls, value):
        if value is None or type(value) is date:
            return value
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            raise ValueError("Use a date-only YYYY-MM-DD follow-up date")
        return value

    @model_validator(mode="after")
    def follow_up_only(self):
        if self.follow_up_date is not None and self.status != "follow_up":
            raise ValueError("A follow-up date is only allowed for follow-up status")
        return self


class PropertyReviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    status: ReviewStatus = "unreviewed"
    version: int = 0
    note: str | None = None
    follow_up_date: date | None = None
    updated_at: datetime | None = None

    @field_validator("updated_at")
    @classmethod
    def utc_timestamp(cls, value):
        if value is None:
            return value
        return (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )


class PropertyReviewEnvelope(BaseModel):
    review: PropertyReviewResponse


class PropertyReviewItem(BaseModel):
    property: IntakePropertyResponse
    review: PropertyReviewResponse


class PropertyReviewList(BaseModel):
    items: list[PropertyReviewItem]
    has_more: bool
    limit: int
    offset: int
    next_offset: int | None
