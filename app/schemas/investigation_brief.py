"""Bounded factual research briefs; no investment recommendation."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict


class BriefItem(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BriefObservation(BriefItem):
    kind: Literal["first_observation", "raw_changed", "raw_unchanged", "unavailable"]
    changed_fields: list[str]
    other_fields_changed: bool
    current_raw_id: str | None
    previous_raw_id: str | None
    observed_at: datetime | None
    source_updated_at: datetime | None
    summary: str


class BriefFact(BriefItem):
    label: str
    value: str
    evidence_id: str | None


class BriefCompany(BriefItem):
    id: str
    name: str
    review_status: str
    confidence: float
    needs_reverification: bool


class BriefRelatedEntity(BriefItem):
    id: str
    name: str
    entity_type: str
    relationship_type: str
    is_current: bool
    confidence: float
    evidence_ids: list[str]


class BriefHypothesis(BriefItem):
    statement: str
    basis: str
    confidence: Literal["unassessed"] = "unassessed"


class BriefCounterevidence(BriefItem):
    statement: str
    evidence_ids: list[str]


class BriefSource(BriefItem):
    evidence_id: str
    source_name: str
    url: str | None
    observed_at: datetime | None
    content_hash: str | None


class BriefLimits(BriefItem):
    companies_truncated: bool
    related_entities_truncated: bool
    history_truncated: bool
    payload_unavailable: bool


class InvestigationBriefResponse(BriefItem):
    schema_version: Literal["1"] = "1"
    permit_id: str
    generated_at: datetime
    evidence_fingerprint: str
    title: str
    reference: str
    location: str | None
    filing_status: str | None
    approval_stage: str | None
    observation: BriefObservation
    facts: list[BriefFact]
    companies: list[BriefCompany]
    related_entities: list[BriefRelatedEntity]
    hypotheses: list[BriefHypothesis]
    counterevidence: list[BriefCounterevidence]
    unknowns: list[str]
    next_steps: list[str]
    sources: list[BriefSource]
    limits: BriefLimits
