from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, field_validator


class InputModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class RegisterRequest(InputModel):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=12, max_length=128)
    invite_code: str = Field(min_length=1, max_length=256)


class LoginRequest(InputModel):
    email: EmailStr = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: str
    role: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    expires_in: int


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
    owner_id: UUID
    created_at: datetime


class IncidentPage(BaseModel):
    items: list[IncidentResponse]
    total: int
    limit: int
    offset: int


class HealthResponse(BaseModel):
    status: Literal['ok'] = 'ok'
    database: Literal['ok'] = 'ok'
