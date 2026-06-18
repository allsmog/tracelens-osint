"""Scan comparison.

Answers the vision question "what changed since the last scan?" by diffing two
:class:`UsernameScan` objects for the same username and reporting per-source
changes: profiles that appeared or disappeared, status flips, and meaningful
confidence shifts. Used by re-checks, monitoring, and the API.
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from tracelens.models import MatchStatus, SourceResult, UsernameScan

#: Minimum confidence delta (same status) considered a meaningful change.
CONFIDENCE_DELTA = 0.1


class ChangeType(str, Enum):
    appeared = "appeared"
    disappeared = "disappeared"
    status_changed = "status_changed"
    confidence_changed = "confidence_changed"
    added_source = "added_source"
    removed_source = "removed_source"


class SourceChange(BaseModel):
    source_id: str
    source_name: str
    change: ChangeType
    old_status: MatchStatus | None = None
    new_status: MatchStatus | None = None
    old_confidence: float | None = None
    new_confidence: float | None = None
    detail: str = ""


class ScanDiff(BaseModel):
    username: str
    old_scan_id: str | None = None
    new_scan_id: str | None = None
    changes: list[SourceChange] = Field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return bool(self.changes)


def _by_id(scan: UsernameScan) -> dict[str, SourceResult]:
    return {r.source_id: r for r in scan.results}


def diff_scans(old: UsernameScan, new: UsernameScan) -> ScanDiff:
    """Compute the per-source diff between two scans of the same username."""
    old_map = _by_id(old)
    new_map = _by_id(new)
    changes: list[SourceChange] = []

    for sid, new_r in new_map.items():
        old_r = old_map.get(sid)
        if old_r is None:
            changes.append(
                SourceChange(
                    source_id=sid,
                    source_name=new_r.source_name,
                    change=ChangeType.added_source,
                    new_status=new_r.status,
                    new_confidence=new_r.confidence,
                    detail="Source was not present in the previous scan.",
                )
            )
            continue

        if old_r.is_match and not new_r.is_match:
            changes.append(
                SourceChange(
                    source_id=sid,
                    source_name=new_r.source_name,
                    change=ChangeType.disappeared,
                    old_status=old_r.status,
                    new_status=new_r.status,
                    old_confidence=old_r.confidence,
                    new_confidence=new_r.confidence,
                    detail="Profile no longer matches.",
                )
            )
        elif not old_r.is_match and new_r.is_match:
            changes.append(
                SourceChange(
                    source_id=sid,
                    source_name=new_r.source_name,
                    change=ChangeType.appeared,
                    old_status=old_r.status,
                    new_status=new_r.status,
                    old_confidence=old_r.confidence,
                    new_confidence=new_r.confidence,
                    detail="Profile now matches.",
                )
            )
        elif old_r.status != new_r.status:
            changes.append(
                SourceChange(
                    source_id=sid,
                    source_name=new_r.source_name,
                    change=ChangeType.status_changed,
                    old_status=old_r.status,
                    new_status=new_r.status,
                    old_confidence=old_r.confidence,
                    new_confidence=new_r.confidence,
                    detail=f"Status changed {old_r.status.value} -> {new_r.status.value}.",
                )
            )
        elif abs(old_r.confidence - new_r.confidence) >= CONFIDENCE_DELTA:
            changes.append(
                SourceChange(
                    source_id=sid,
                    source_name=new_r.source_name,
                    change=ChangeType.confidence_changed,
                    old_status=old_r.status,
                    new_status=new_r.status,
                    old_confidence=old_r.confidence,
                    new_confidence=new_r.confidence,
                    detail=f"Confidence moved {old_r.confidence:.2f} -> {new_r.confidence:.2f}.",
                )
            )

    for sid, old_r in old_map.items():
        if sid not in new_map:
            changes.append(
                SourceChange(
                    source_id=sid,
                    source_name=old_r.source_name,
                    change=ChangeType.removed_source,
                    old_status=old_r.status,
                    old_confidence=old_r.confidence,
                    detail="Source was present in the previous scan but not this one.",
                )
            )

    return ScanDiff(
        username=new.username,
        old_scan_id=old.scan_id,
        new_scan_id=new.scan_id,
        changes=changes,
    )
