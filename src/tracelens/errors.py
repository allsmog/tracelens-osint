"""Exception hierarchy for TraceLens.

All TraceLens-specific errors derive from :class:`TraceLensError` so callers can
catch the whole family with a single ``except`` clause while still being able to
discriminate between failure modes when they need to.
"""

from __future__ import annotations


class TraceLensError(Exception):
    """Base class for every error raised by TraceLens."""


class ConfigurationError(TraceLensError):
    """Raised when configuration or environment is invalid."""


class CatalogError(TraceLensError):
    """Raised when a source catalog cannot be loaded or validated."""


class SourceError(TraceLensError):
    """Raised when a single source adapter is misconfigured."""


class UsernameValidationError(TraceLensError, ValueError):
    """Raised when a username fails validation for a given source."""


class CacheError(TraceLensError):
    """Raised when the result cache cannot be read or written."""


class EvidenceError(TraceLensError):
    """Raised when evidence capture fails irrecoverably."""


class ReportError(TraceLensError):
    """Raised when a report cannot be rendered."""


class VerificationError(TraceLensError):
    """Raised when the AI verification layer fails."""


class DependencyMissingError(TraceLensError):
    """Raised when an optional dependency is required but not installed.

    The message names both the missing import and the extra that provides it so
    the user can recover with a single ``pip install`` command.
    """

    def __init__(self, feature: str, package: str, extra: str) -> None:
        self.feature = feature
        self.package = package
        self.extra = extra
        super().__init__(
            f"{feature} requires the optional dependency '{package}'. "
            f"Install it with: pip install 'tracelens[{extra}]'"
        )


class CaseStoreError(TraceLensError):
    """Raised when the case workspace store cannot complete an operation."""


class CaseNotFoundError(CaseStoreError):
    """Raised when a requested case does not exist."""


class ScanNotFoundError(CaseStoreError):
    """Raised when a requested scan does not exist."""
