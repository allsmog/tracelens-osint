from __future__ import annotations

from tracelens.ai import HeuristicVerifier, get_verifier, verify_scan
from tracelens.cluster import cluster_results, detect_false_positives, shared_tokens
from tracelens.models import (
    EvidenceSignal,
    MatchStatus,
    PageEvidence,
    SignalCategory,
    SourceResult,
    UsernameScan,
)


def _scan() -> UsernameScan:
    return UsernameScan(
        username="alice",
        results=[
            SourceResult(
                source_id="github",
                source_name="GitHub",
                profile_url="https://github.com/alice",
                status=MatchStatus.found,
                confidence=0.85,
                evidence=PageEvidence(
                    requested_url="https://github.com/alice", title="alice (Alice Smith)"
                ),
            ),
            SourceResult(
                source_id="devto",
                source_name="DEV",
                profile_url="https://dev.to/alice",
                status=MatchStatus.found,
                confidence=0.8,
                evidence=PageEvidence(
                    requested_url="https://dev.to/alice", title="Alice Smith - DEV"
                ),
            ),
            SourceResult(
                source_id="weak",
                source_name="Weak",
                profile_url="https://weak/alice",
                status=MatchStatus.possible,
                confidence=0.7,
                reliability=0.4,
            ),
        ],
    )


def test_shared_tokens_finds_recurring_name() -> None:
    scan = _scan()
    found = [r for r in scan.results if r.status == MatchStatus.found]
    tokens = shared_tokens(found, "alice")
    assert "alice" in tokens
    assert "smith" in tokens


def test_cluster_results() -> None:
    clusters = cluster_results(_scan())
    primary = next(c for c in clusters if c.label.startswith("Primary"))
    assert set(primary.members) == {"github", "devto"}
    assert primary.confidence > 0.8


def test_detect_false_positives_flags_low_reliability() -> None:
    flags = detect_false_positives(_scan())
    assert any(f.source_id == "weak" for f in flags)


def test_detect_false_positives_thin_evidence() -> None:
    scan = UsernameScan(
        username="x",
        results=[
            SourceResult(
                source_id="s",
                source_name="S",
                profile_url="https://s/x",
                status=MatchStatus.possible,
                confidence=0.5,
                signals=[
                    EvidenceSignal(
                        name="http_200", weight=0.35, reason="200", category=SignalCategory.http
                    )
                ],
            )
        ],
    )
    flags = detect_false_positives(scan)
    assert flags and flags[0].source_id == "s"


async def test_heuristic_verifier() -> None:
    report = await HeuristicVerifier().verify(_scan())
    assert report.provider == "heuristic"
    assert report.summary and "alice" in report.summary
    assert report.clusters


def test_get_verifier_without_key_is_heuristic(settings) -> None:
    verifier = get_verifier(settings)
    assert verifier.name == "heuristic"


async def test_verify_scan_uses_heuristic_when_no_ai(settings) -> None:
    report = await verify_scan(_scan(), settings=settings, prefer_ai=False)
    assert report.provider == "heuristic"
