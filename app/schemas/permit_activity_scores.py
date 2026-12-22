"""Descriptive filing-recency contract, separate from investment research."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class PermitActivityScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    state: str
    jurisdiction: str
    total: int = Field(ge=1)
    dated: int = Field(ge=0)
    recent: int = Field(ge=0)
    undated: int = Field(ge=0)
    future_dated: int = Field(ge=0)
    score: float | None = Field(ge=0, le=100, allow_inf_nan=False)
    status: Literal["available", "missing_dates", "unknown_geography"]


class PermitActivityScoresResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_version: Literal["permit-recency-v1"] = "permit-recency-v1"
    measured_at: datetime
    window_start: datetime
    window_days: Literal[180] = 180
    state: str | None
    items: list[PermitActivityScore] = Field(max_length=100)
    limit: int = Field(ge=1, le=100)
    offset: int = Field(ge=0, le=100000)
    next_offset: int | None
    previous_offset: int | None


class PermitActivityRegion(BaseModel):
    model_config = ConfigDict(extra="forbid")
    state: str = Field(pattern=r"^(?:[A-Z]{2}|__unknown__)$")
    total: int = Field(ge=1)
    jurisdictions: int = Field(ge=1)


class PermitActivityRegionsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    measured_at: datetime
    total_records: int = Field(ge=0)
    total_jurisdictions: int = Field(ge=0)
    regions: list[PermitActivityRegion] = Field(max_length=52)
