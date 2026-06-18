"""Confidence scoring.

The scorer turns a list of :class:`EvidenceSignal` plus a source reliability
prior into a calibrated confidence in ``[0, 1]`` and a :class:`MatchStatus`.
The model is intentionally simple and transparent — every number that moves the
score is an explicit, analyst-readable signal — because the product promise is
*defensible* evidence, not a black box.
"""

from __future__ import annotations

from tracelens.models import EvidenceSignal, MatchStatus, SignalCategory

# Neutral prior before any evidence: we know nothing, so 50/50.
NEUTRAL_PRIOR = 0.5

# Status thresholds applied to the final confidence.
FOUND_THRESHOLD = 0.75
POSSIBLE_THRESHOLD = 0.45

# Sources below this reliability cannot reach "found" on weak evidence alone.
LOW_RELIABILITY = 0.6
LOW_RELIABILITY_CAP = 0.72

# Canonical signal weights, shared by the detection code so scoring stays in sync.
W_HTTP_200 = 0.35
W_HTTP_ABSENT_STATUS = -0.5
W_HTTP_OTHER = -0.1
W_PRESENT_MARKER = 0.35
W_ABSENT_MARKER = -0.5
W_REDIRECT_ABSENT = -0.45
W_NO_MARKER_AMBIGUOUS = 0.0  # page loaded but neither present nor absent confirmed
MAX_POSITIVE_MARKER_CONTRIBUTION = 0.45


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def reliability_signal(reliability: float) -> EvidenceSignal | None:
    """An informational (weight-0) signal explaining a low-reliability cap."""
    if reliability >= LOW_RELIABILITY:
        return None
    return EvidenceSignal(
        name="low_source_reliability",
        weight=0.0,
        reason=(
            f"Source reliability prior is low ({reliability:.2f}); "
            f"confidence is capped at {LOW_RELIABILITY_CAP:.2f}."
        ),
        category=SignalCategory.reliability,
    )


def score(
    signals: list[EvidenceSignal],
    *,
    reliability: float = 1.0,
) -> tuple[float, MatchStatus]:
    """Return ``(confidence, status)`` for the given signals.

    Positive-marker contributions are capped so that a noisy page full of
    keyword hits cannot manufacture certainty; a single decisive absent marker
    still drives the score down.
    """
    positive_markers = sum(
        s.weight
        for s in signals
        if s.category == SignalCategory.marker and s.weight > 0
    )
    capped_positive = min(positive_markers, MAX_POSITIVE_MARKER_CONTRIBUTION)
    other = sum(
        s.weight
        for s in signals
        if not (s.category == SignalCategory.marker and s.weight > 0)
    )

    confidence = clamp(NEUTRAL_PRIOR + capped_positive + other)

    if reliability < LOW_RELIABILITY:
        confidence = min(confidence, LOW_RELIABILITY_CAP)

    if confidence >= FOUND_THRESHOLD:
        status = MatchStatus.found
    elif confidence >= POSSIBLE_THRESHOLD:
        status = MatchStatus.possible
    else:
        status = MatchStatus.rejected
    return confidence, status


def explain(signals: list[EvidenceSignal]) -> list[str]:
    """Render signals as human-readable ``"+0.35 · reason"`` lines, strongest first."""
    ordered = sorted(signals, key=lambda s: abs(s.weight), reverse=True)
    return [f"{s.weight:+.2f} · {s.reason}" for s in ordered]
