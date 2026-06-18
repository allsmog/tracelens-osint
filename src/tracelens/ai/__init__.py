"""AI-assisted verification for TraceLens.

Public surface:

- :class:`HeuristicVerifier` — deterministic, always available.
- :class:`AnthropicVerifier` — Claude-backed, requires ``[ai]`` extra + API key.
- :func:`get_verifier` / :func:`verify_scan` — selection and one-shot helpers.
"""

from __future__ import annotations

from tracelens.ai.base import HeuristicVerifier, Verifier, build_summary
from tracelens.config import Settings, get_settings
from tracelens.errors import VerificationError
from tracelens.logging import get_logger
from tracelens.models import UsernameScan, VerificationReport

_logger = get_logger("ai")

__all__ = [
    "HeuristicVerifier",
    "Verifier",
    "build_summary",
    "get_verifier",
    "verify_scan",
]


def get_verifier(settings: Settings | None = None, *, prefer_ai: bool = True) -> Verifier:
    """Return the best available verifier for the current configuration.

    Prefers the Anthropic verifier when an API key and the ``[ai]`` extra are
    present; otherwise returns the deterministic heuristic verifier.
    """
    settings = settings or get_settings()
    if prefer_ai and settings.ai_available:
        try:
            from tracelens.ai.anthropic_provider import AnthropicVerifier

            return AnthropicVerifier(settings)
        except Exception as exc:  # missing dep / bad key -> degrade gracefully
            _logger.warning("Falling back to heuristic verifier: %s", exc)
    return HeuristicVerifier()


async def verify_scan(
    scan: UsernameScan,
    *,
    settings: Settings | None = None,
    prefer_ai: bool = True,
) -> VerificationReport:
    """Verify a scan, falling back to the heuristic verifier on any AI failure."""
    settings = settings or get_settings()
    verifier = get_verifier(settings, prefer_ai=prefer_ai)
    try:
        return await verifier.verify(scan)
    except VerificationError as exc:
        if verifier.name != "heuristic":
            _logger.warning("AI verification failed (%s); using heuristic fallback.", exc)
            return await HeuristicVerifier().verify(scan)
        raise
