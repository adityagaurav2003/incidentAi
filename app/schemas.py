from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Severity(StrEnum):
    low = 'low'
    medium = 'medium'
    high = 'high'
    critical = 'critical'


class InvestigationStatus(StrEnum):
    pending = 'pending'
    running = 'running'
    awaiting_review = 'awaiting_review'
    approved = 'approved'
    rejected = 'rejected'
    failed = 'failed'


class IncidentCreate(InputModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: str = Field(default='', max_length=10000)
    service: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    severity: Severity = Severity.medium
    logs: str = Field(min_length=1, max_length=100000)

    @field_validator('logs')
    @classmethod
    def nonblank_logs(cls, value: str) -> str:
        if not value.strip():
            raise ValueError('Logs must contain non-whitespace text')
        return value


class IncidentResponse(IncidentCreate):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    created_at: datetime


class IncidentPage(BaseModel):
    items: list[IncidentResponse]
    total: int
    limit: int
    offset: int


class HealthResponse(BaseModel):
    status: Literal['ok'] = 'ok'
    database: Literal['ok'] = 'ok'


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
    mode: Literal['live'] = 'live'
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
