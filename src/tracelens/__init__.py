"""TraceLens — evidence-grade username intelligence.

TraceLens owns the layer *after* discovery: verification, evidence, source
reliability, and reporting. The public API below is stable; deeper modules
(``tracelens.sources``, ``tracelens.api`` …) are available for advanced use.
"""

from __future__ import annotations

from tracelens.catalog import Catalog, SourceSpec, load_catalog
from tracelens.config import Settings, get_settings
from tracelens.models import (
    Case,
    CaseStatus,
    EvidenceSignal,
    HealthReport,
    IdentityCluster,
    MatchStatus,
    PageEvidence,
    SourceHealth,
    SourceResult,
    UsernameScan,
    VerificationReport,
)
from tracelens.scanner import scan_username
from tracelens.version import __version__

__all__ = [
    "Case",
    "CaseStatus",
    "Catalog",
    "EvidenceSignal",
    "HealthReport",
    "IdentityCluster",
    "MatchStatus",
    "PageEvidence",
    "Settings",
    "SourceHealth",
    "SourceResult",
    "SourceSpec",
    "UsernameScan",
    "VerificationReport",
    "__version__",
    "get_settings",
    "load_catalog",
    "scan_username",
]
