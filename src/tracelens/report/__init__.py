"""Report generation for TraceLens (JSON and HTML)."""

from __future__ import annotations

from tracelens.report.csv_report import scan_to_csv, write_csv_report
from tracelens.report.html import build_context, render_html_report, write_html_report
from tracelens.report.json_report import (
    load_scan,
    scan_to_dict,
    scan_to_json,
    write_json_report,
)
from tracelens.report.xlsx_report import write_xlsx_report

__all__ = [
    "build_context",
    "load_scan",
    "render_html_report",
    "scan_to_csv",
    "scan_to_dict",
    "scan_to_json",
    "write_csv_report",
    "write_html_report",
    "write_json_report",
    "write_xlsx_report",
]
