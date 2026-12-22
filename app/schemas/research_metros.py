"""Customer-safe annual reference catalogue; not measured local coverage."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ResearchMetro(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cbsa: str = Field(pattern=r"^[0-9]{5}$")
    name: str = Field(min_length=1, max_length=300)
    score: float | None = Field(ge=0, le=1, allow_inf_nan=False)


class ResearchMetrosResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_version: str
    input_mode: Literal["release_reference"] = "release_reference"
    year: int
    captured_at: datetime
    cohort_size: int = Field(ge=1)
    metros: list[ResearchMetro] = Field(max_length=2000)
