"""Request and response schemas for the TraceLens API."""

from __future__ import annotations

from pydantic import BaseModel, Field

from tracelens.models import CaseStatus


class ScanRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    sources: list[str] | None = None
    categories: list[str] | None = None
    min_reliability: float | None = Field(default=None, ge=0.0, le=1.0)
    capture_evidence: bool = True
    verify: bool = False
    prefer_ai: bool = True


class HealthCheckRequest(BaseModel):
    sources: list[str] | None = None
    categories: list[str] | None = None


class CaseCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    subjects: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class CaseUpdateRequest(BaseModel):
    name: str | None = None
    description: str | None = None
    status: CaseStatus | None = None
    subjects: list[str] | None = None
    tags: list[str] | None = None
    notes: str | None = None


class ScheduleCreateRequest(BaseModel):
    username: str = Field(min_length=1, max_length=200)
    interval_seconds: int = Field(ge=60, description="Minimum 60s between re-checks.")
    sources: list[str] | None = None
    categories: list[str] | None = None
    case_id: str | None = None
    label: str = ""


class SourceInfo(BaseModel):
    id: str
    name: str
    category: str
    detection: str
    reliability: float
    tags: list[str]


class CatalogResponse(BaseModel):
    version: str
    count: int
    sources: list[SourceInfo]
