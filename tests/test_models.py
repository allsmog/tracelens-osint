from __future__ import annotations

from tracelens.models import (
    IdentityCluster,
    MatchStatus,
    SourceResult,
    UsernameScan,
    VerificationReport,
)


def _scan() -> UsernameScan:
    return UsernameScan(
        username="example",
        results=[
            SourceResult(
                source_id="one",
                source_name="One",
                profile_url="https://example.com/one",
                status=MatchStatus.found,
                confidence=0.9,
            ),
            SourceResult(
                source_id="two",
                source_name="Two",
                profile_url="https://example.com/two",
                status=MatchStatus.possible,
                confidence=0.5,
            ),
            SourceResult(
                source_id="three",
                source_name="Three",
                profile_url="https://example.com/three",
                status=MatchStatus.rejected,
                confidence=0.1,
            ),
            SourceResult(
                source_id="four",
                source_name="Four",
                profile_url="https://example.com/four",
                status=MatchStatus.blocked,
                confidence=0.3,
            ),
        ],
    )


def test_username_scan_counts() -> None:
    scan = _scan()
    assert scan.found_count == 1
    assert scan.possible_count == 1
    assert scan.rejected_count == 1
    assert scan.blocked_count == 1
    assert scan.error_count == 0
    assert scan.total == 4


def test_summary_and_matches() -> None:
    scan = _scan()
    assert scan.summary() == {
        "found": 1,
        "possible": 1,
        "rejected": 1,
        "blocked": 1,
        "error": 0,
        "total": 4,
    }
    # matches are found+possible, most confident first
    assert [r.source_id for r in scan.matches] == ["one", "two"]


def test_status_is_match() -> None:
    assert MatchStatus.found.is_match
    assert MatchStatus.possible.is_match
    assert not MatchStatus.rejected.is_match
    assert not MatchStatus.blocked.is_match


def test_scan_json_roundtrip_with_verification() -> None:
    scan = _scan()
    scan.verification = VerificationReport(
        summary="ok",
        clusters=[IdentityCluster(label="c", members=["one"], confidence=0.8)],
        provider="heuristic",
    )
    raw = scan.model_dump_json()
    restored = UsernameScan.model_validate_json(raw)
    assert restored.username == "example"
    assert restored.verification is not None
    assert restored.verification.clusters[0].members == ["one"]


def test_scan_has_id_and_version() -> None:
    scan = _scan()
    assert scan.scan_id
    assert scan.tool_version
