from __future__ import annotations

from tracelens.diff import ChangeType, diff_scans
from tracelens.models import MatchStatus, SourceResult, UsernameScan


def _scan(results: list[SourceResult]) -> UsernameScan:
    return UsernameScan(username="u", results=results)


def _r(sid: str, status: MatchStatus, conf: float) -> SourceResult:
    return SourceResult(
        source_id=sid,
        source_name=sid.title(),
        profile_url=f"https://{sid}/u",
        status=status,
        confidence=conf,
    )


def test_appeared_and_disappeared() -> None:
    old = _scan([_r("a", MatchStatus.rejected, 0.1), _r("b", MatchStatus.found, 0.9)])
    new = _scan([_r("a", MatchStatus.found, 0.9), _r("b", MatchStatus.rejected, 0.1)])
    diff = diff_scans(old, new)
    by_source = {c.source_id: c.change for c in diff.changes}
    assert by_source["a"] == ChangeType.appeared
    assert by_source["b"] == ChangeType.disappeared


def test_status_and_confidence_changes() -> None:
    old = _scan([_r("a", MatchStatus.found, 0.9), _r("b", MatchStatus.found, 0.9)])
    new = _scan([_r("a", MatchStatus.possible, 0.6), _r("b", MatchStatus.found, 0.95)])
    diff = diff_scans(old, new)
    by_source = {c.source_id: c.change for c in diff.changes}
    assert by_source["a"] == ChangeType.status_changed
    # 0.9 -> 0.95 is below the 0.1 threshold -> no change recorded
    assert "b" not in by_source


def test_added_and_removed_sources() -> None:
    old = _scan([_r("a", MatchStatus.found, 0.9)])
    new = _scan([_r("b", MatchStatus.found, 0.9)])
    diff = diff_scans(old, new)
    changes = {c.source_id: c.change for c in diff.changes}
    assert changes["b"] == ChangeType.added_source
    assert changes["a"] == ChangeType.removed_source


def test_no_changes() -> None:
    old = _scan([_r("a", MatchStatus.found, 0.9)])
    new = _scan([_r("a", MatchStatus.found, 0.92)])
    diff = diff_scans(old, new)
    assert not diff.has_changes
