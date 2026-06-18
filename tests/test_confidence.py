from __future__ import annotations

from tracelens.confidence import (
    LOW_RELIABILITY_CAP,
    W_ABSENT_MARKER,
    W_HTTP_200,
    explain,
    reliability_signal,
    score,
)
from tracelens.models import EvidenceSignal, MatchStatus, SignalCategory


def _sig(weight: float, category: SignalCategory = SignalCategory.http) -> EvidenceSignal:
    return EvidenceSignal(name="s", weight=weight, reason="r", category=category)


def test_no_signals_is_possible() -> None:
    conf, status = score([])
    assert conf == 0.5
    assert status == MatchStatus.possible


def test_http_200_is_found() -> None:
    conf, status = score([_sig(W_HTTP_200)])
    assert conf == 0.85
    assert status == MatchStatus.found


def test_absent_marker_is_rejected() -> None:
    conf, status = score([_sig(W_ABSENT_MARKER)])
    assert conf == 0.0
    assert status == MatchStatus.rejected


def test_low_reliability_caps_to_possible() -> None:
    conf, status = score([_sig(W_HTTP_200)], reliability=0.4)
    assert conf == LOW_RELIABILITY_CAP
    assert status == MatchStatus.possible


def test_positive_marker_contribution_is_capped() -> None:
    markers = [_sig(0.35, SignalCategory.marker) for _ in range(5)]
    conf, status = score(markers)
    # 5 * 0.35 would be 1.75; capped at 0.45 -> 0.95
    assert conf == 0.95
    assert status == MatchStatus.found


def test_reliability_signal() -> None:
    assert reliability_signal(1.0) is None
    sig = reliability_signal(0.4)
    assert sig is not None
    assert sig.weight == 0.0
    assert sig.category == SignalCategory.reliability


def test_explain_orders_by_magnitude() -> None:
    lines = explain([_sig(0.1), _sig(-0.5), _sig(0.35)])
    assert lines[0].startswith("-0.50")
    assert lines[-1].startswith("+0.10")
