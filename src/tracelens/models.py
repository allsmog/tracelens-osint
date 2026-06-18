"""Core domain models for TraceLens.

These Pydantic models are the stable contract shared by the scanner, evidence
layer, AI verification, reporting, and the hosted API. They are deliberately
serialisation-friendly (``model_dump(mode="json")`` produces clean JSON) so a
scan can be persisted, re-loaded, diffed, and reported on without loss.
"""

from __future__ import annotations

from datetime import UTC, datetime
from enum import Enum
from uuid import uuid4

from pydantic import BaseModel, Field

from tracelens.version import __version__


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    return uuid4().hex


class MatchStatus(str, Enum):
    """Outcome of evaluating a single source for a username."""

    found = "found"
    possible = "possible"
    rejected = "rejected"
    blocked = "blocked"
    error = "error"
    unknown = "unknown"

    @property
    def is_match(self) -> bool:
        return self in (MatchStatus.found, MatchStatus.possible)


class DetectionMethod(str, Enum):
    """How a source decides whether a profile exists."""

    status_code = "status_code"
    message = "message"
    response_url = "response_url"


class SignalCategory(str, Enum):
    """Coarse grouping for evidence signals, used for explanation and weighting."""

    http = "http"
    marker = "marker"
    redirect = "redirect"
    evidence = "evidence"
    reliability = "reliability"
    ai = "ai"


class EvidenceSignal(BaseModel):
    """A single piece of evidence contributing to (or against) a match.

    ``weight`` is a signed contribution in ``[-1, 1]``; positive supports a
    match, negative argues against it. ``reason`` is analyst-readable.
    """

    name: str
    weight: float = Field(ge=-1.0, le=1.0)
    reason: str
    category: SignalCategory = SignalCategory.http


class PageEvidence(BaseModel):
    """Captured response metadata that makes a result reproducible and defensible."""

    requested_url: str
    final_url: str | None = None
    http_status: int | None = None
    title: str | None = None
    canonical_url: str | None = None
    og_title: str | None = None
    og_description: str | None = None
    og_image: str | None = None
    content_type: str | None = None
    content_length: int | None = None
    content_sha256: str | None = None
    redirect_chain: list[str] = Field(default_factory=list)
    elapsed_ms: int | None = None
    server: str | None = None
    screenshot_path: str | None = None
    captured_at: datetime = Field(default_factory=_utcnow)


class SourceResult(BaseModel):
    """The result of checking one source for one username."""

    source_id: str
    source_name: str
    category: str = "other"
    profile_url: str
    status: MatchStatus
    confidence: float = Field(ge=0.0, le=1.0)
    reliability: float = Field(default=1.0, ge=0.0, le=1.0)
    signals: list[EvidenceSignal] = Field(default_factory=list)
    evidence: PageEvidence | None = None
    checked_at: datetime = Field(default_factory=_utcnow)
    http_status: int | None = None
    elapsed_ms: int | None = None
    error: str | None = None
    from_cache: bool = False

    @property
    def is_match(self) -> bool:
        return self.status.is_match


class ScanOptions(BaseModel):
    """Echo of the parameters used for a scan (for reproducibility)."""

    sources: list[str] | None = None
    categories: list[str] | None = None
    timeout_seconds: float | None = None
    concurrency: int | None = None
    capture_evidence: bool = True
    capture_screenshots: bool = False
    cache_enabled: bool = True
    ai_verified: bool = False


class UsernameScan(BaseModel):
    """A complete scan of one username across a set of sources."""

    username: str
    results: list[SourceResult]
    scan_id: str = Field(default_factory=_new_id)
    generated_at: datetime = Field(default_factory=_utcnow)
    duration_seconds: float | None = None
    tool_version: str = __version__
    catalog_version: str | None = None
    options: ScanOptions | None = None
    verification: VerificationReport | None = None

    # --- counts ----------------------------------------------------------
    def _count(self, status: MatchStatus) -> int:
        return sum(1 for r in self.results if r.status == status)

    @property
    def found_count(self) -> int:
        return self._count(MatchStatus.found)

    @property
    def possible_count(self) -> int:
        return self._count(MatchStatus.possible)

    @property
    def rejected_count(self) -> int:
        return self._count(MatchStatus.rejected)

    @property
    def blocked_count(self) -> int:
        return self._count(MatchStatus.blocked)

    @property
    def error_count(self) -> int:
        return self._count(MatchStatus.error)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def matches(self) -> list[SourceResult]:
        """Found + possible results, most confident first."""
        matched = [r for r in self.results if r.is_match]
        return sorted(matched, key=lambda r: r.confidence, reverse=True)

    def summary(self) -> dict[str, int]:
        return {
            "found": self.found_count,
            "possible": self.possible_count,
            "rejected": self.rejected_count,
            "blocked": self.blocked_count,
            "error": self.error_count,
            "total": self.total,
        }


class IdentityCluster(BaseModel):
    """A set of source results judged likely to belong to the same identity."""

    cluster_id: str = Field(default_factory=_new_id)
    label: str
    members: list[str]
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str | None = None
    shared_signals: list[str] = Field(default_factory=list)


class FalsePositiveFlag(BaseModel):
    """A result flagged as a likely false positive."""

    source_id: str
    reason: str
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class VerificationReport(BaseModel):
    """Output of the AI (or heuristic) verification layer."""

    summary: str | None = None
    clusters: list[IdentityCluster] = Field(default_factory=list)
    false_positives: list[FalsePositiveFlag] = Field(default_factory=list)
    provider: str | None = None
    model: str | None = None
    generated_at: datetime = Field(default_factory=_utcnow)


class SourceHealth(BaseModel):
    """Result of probing a source with known-present and known-absent handles."""

    source_id: str
    source_name: str
    healthy: bool
    present_detected: bool | None = None
    absent_detected: bool | None = None
    present_probe_status: MatchStatus | None = None
    absent_probe_status: MatchStatus | None = None
    latency_ms: int | None = None
    detail: str = ""
    error: str | None = None
    checked_at: datetime = Field(default_factory=_utcnow)


class HealthReport(BaseModel):
    """Aggregated source-health results."""

    catalog_version: str | None = None
    generated_at: datetime = Field(default_factory=_utcnow)
    results: list[SourceHealth] = Field(default_factory=list)

    @property
    def healthy_count(self) -> int:
        return sum(1 for r in self.results if r.healthy)

    @property
    def unhealthy_count(self) -> int:
        return sum(1 for r in self.results if not r.healthy)


# --- case workspace (hosted workflow) -----------------------------------


class CaseStatus(str, Enum):
    open = "open"
    closed = "closed"
    archived = "archived"


class Case(BaseModel):
    """An investigation workspace grouping subjects, scans, and notes."""

    id: str = Field(default_factory=_new_id)
    name: str
    description: str = ""
    status: CaseStatus = CaseStatus.open
    subjects: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    scan_ids: list[str] = Field(default_factory=list)
    notes: str = ""
    created_at: datetime = Field(default_factory=_utcnow)
    updated_at: datetime = Field(default_factory=_utcnow)


class AuditEvent(BaseModel):
    """An immutable audit-log entry for team / API accountability."""

    id: str = Field(default_factory=_new_id)
    timestamp: datetime = Field(default_factory=_utcnow)
    actor: str = "system"
    action: str
    target: str | None = None
    details: dict[str, object] = Field(default_factory=dict)


# Resolve forward references (``UsernameScan.verification`` points at a model
# defined later in this module).
UsernameScan.model_rebuild()
