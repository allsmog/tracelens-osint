"""XLSX report export (optional).

Sherlock parity for spreadsheet output. ``openpyxl`` is an optional dependency
(``pip install 'tracelens[xlsx]'``) and is imported lazily, so the core install
never requires it; callers get a clear :class:`DependencyMissingError` otherwise.
CSV (always available) is the dependency-free equivalent.
"""

from __future__ import annotations

from pathlib import Path

from tracelens.errors import DependencyMissingError
from tracelens.models import UsernameScan
from tracelens.report.csv_report import FIELDS, _row


def write_xlsx_report(
    scan: UsernameScan, path: str | Path, *, found_only: bool = False
) -> Path:
    """Write a scan as an .xlsx workbook to ``path``."""
    try:
        from openpyxl import Workbook
    except ImportError as exc:  # pragma: no cover - exercised only without the extra
        raise DependencyMissingError("XLSX export", "openpyxl", "xlsx") from exc

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "tracelens"
    sheet.append(FIELDS)
    for result in scan.results:
        if found_only and not result.is_match:
            continue
        row = _row(scan, result)
        sheet.append([row[field] for field in FIELDS])
    workbook.save(out)
    return out
