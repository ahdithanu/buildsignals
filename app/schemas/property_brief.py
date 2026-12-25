"""A source-bearing research brief, never an underwriting verdict."""

from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.property_evidence import PropertyEvidenceView
from app.schemas.property_review import PropertyReviewResponse


class PropertyBriefStep(BaseModel):
    code: str
    explanation: str
    fact_key: str | None = None
    claim_ids: list[str] = Field(default_factory=list)


class PropertyBrief(BaseModel):
    evidence: PropertyEvidenceView
    review: PropertyReviewResponse
    next_steps: list[PropertyBriefStep] = Field(max_length=17)
    method: Literal["property-brief-v1"] = "property-brief-v1"
    snapshot_fingerprint: str
