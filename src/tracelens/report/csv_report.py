"""CSV report export.

A flat, spreadsheet-friendly view of a scan — one row per source — for analysts
who pipe results into Excel/pandas (parity with Sherlock's ``--csv``).
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

from tracelens.models import SourceResult, UsernameScan

FIELDS = [
    "username",
    "source_id",
    "source_name",
    "category",
    "status",
    "confidence",
    "reliability",
    "profile_url",
    "http_status",
    "title",
    "final_url",
    "content_sha256",
    "checked_at",
]

# Leading characters a spreadsheet may interpret as a formula. Several fields
# (title, final_url, username) come from untrusted scanned pages, so any value
# starting with one of these is escaped to prevent CSV/XLSX formula injection.
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_cell(value: object) -> object:
    """Defang spreadsheet formula injection by prefixing risky string cells."""
    if isinstance(value, str) and value and value[0] in _FORMULA_PREFIXES:
        return "'" + value
    return value


def _row(scan: UsernameScan, result: SourceResult) -> dict[str, object]:
    ev = result.evidence
    row: dict[str, object] = {
        "username": scan.username,
        "source_id": result.source_id,
        "source_name": result.source_name,
        "category": result.category,
        "status": result.status.value,
        "confidence": f"{result.confidence:.4f}",
        "reliability": result.reliability,
        "profile_url": result.profile_url,
        "http_status": result.http_status if result.http_status is not None else "",
        "title": (ev.title if ev else "") or "",
        "final_url": (ev.final_url if ev else "") or "",
        "content_sha256": (ev.content_sha256 if ev else "") or "",
        "checked_at": result.checked_at.isoformat(),
    }
    return {key: sanitize_cell(val) for key, val in row.items()}


def scan_to_csv(scan: UsernameScan, *, found_only: bool = False) -> str:
    """Serialize a scan to CSV text."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FIELDS)
    writer.writeheader()
    for result in scan.results:
        if found_only and not result.is_match:
            continue
        writer.writerow(_row(scan, result))
    return buffer.getvalue()


def write_csv_report(
    scan: UsernameScan, path: str | Path, *, found_only: bool = False
) -> Path:
    """Write a scan as CSV to ``path``, creating parent dirs."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(scan_to_csv(scan, found_only=found_only), encoding="utf-8")
    return out
