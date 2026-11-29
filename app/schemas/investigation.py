from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.api import InputModel, InvestigationStatus


class InternalEvidence(BaseModel):
    title: str
    document_id: UUID
    chunk_id: UUID
    excerpt: str = Field(max_length=2000)


class ExternalReference(BaseModel):
    title: str
    url: str
    excerpt: str = Field(max_length=2000)


class Observation(BaseModel):
    text: str
    log_excerpt: str = ''
    chunk_ids: list[UUID] = Field(default_factory=list)


class Report(BaseModel):
    model_config = ConfigDict(extra='forbid')
    mode: Literal['demo', 'live'] = 'live'
    incident_summary: str
    detected_errors: list[str]
    potential_root_causes: list[str]
    observations: list[Observation]
    hypotheses: list[str]
    internal_evidence: list[InternalEvidence]
    external_references: list[ExternalReference]
    confidence: Literal['low', 'medium', 'high']
    confidence_explanation: str
    diagnostic_actions: list[str]
    suggested_remediation: list[str]
    missing_information: list[str]


class InvestigationStart(InputModel):
    allow_external_search: bool = False


class InvestigationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    incident_id: UUID
    status: InvestigationStatus
    report: Report | None
    status_history: list[dict]
    revision_count: int
    created_at: datetime
    updated_at: datetime


class ReviewRequest(InputModel):
    decision: Literal['approve', 'reject', 'request_revision']
    notes: str = Field(default='', max_length=4000)
