"""HTML report rendering.

Builds a self-contained, evidence-grade HTML report from a :class:`UsernameScan`
using a bundled Jinja2 template. Autoescaping is **on** — page titles, usernames,
and detection markers originate from untrusted remote pages, so every value is
HTML-escaped to prevent report injection.
"""

from __future__ import annotations

import re
from importlib.resources import files
from pathlib import Path
from typing import Any

from jinja2 import Environment, select_autoescape

from tracelens.errors import ReportError
from tracelens.models import MatchStatus, SourceResult, UsernameScan

# Autoescaping handles HTML special characters, but not URL schemes: a scanned
# page or a custom catalog can supply a `javascript:`/`data:` URL that would
# execute when the report's link is clicked. We only emit http(s) links in
# hrefs; anything else is shown as inert escaped text.
_HTTP_SCHEME = re.compile(r"^https?://", re.IGNORECASE)
_DANGEROUS_SCHEME = re.compile(r"^\s*(?:javascript|data|vbscript|file):", re.IGNORECASE)
_MAX_SUMMARY_CHARS = 8000
_MAX_RATIONALE_CHARS = 2000


def safe_href(url: str | None) -> str | None:
    """Return ``url`` only if it is an http(s) link, else ``None``."""
    return url if (url and _HTTP_SCHEME.match(url)) else None


def safe_local_href(path: str | None) -> str | None:
    """Allow a local screenshot path link but reject dangerous URL schemes."""
    return path if (path and not _DANGEROUS_SCHEME.match(path)) else None


def _truncate(text: str | None, limit: int) -> str | None:
    if text and len(text) > limit:
        return text[:limit] + "… (truncated)"
    return text

_STATUS_COLOR = {
    MatchStatus.found: "#36c98b",
    MatchStatus.possible: "#e8b339",
    MatchStatus.rejected: "#6b7280",
    MatchStatus.blocked: "#c084fc",
    MatchStatus.error: "#ef5350",
    MatchStatus.unknown: "#6b7280",
}

_SORT_RANK = {
    MatchStatus.found: 0,
    MatchStatus.possible: 1,
    MatchStatus.blocked: 2,
    MatchStatus.unknown: 3,
    MatchStatus.error: 4,
    MatchStatus.rejected: 5,
}


def _template_text() -> str:
    return files("tracelens.report").joinpath("templates/report.html.j2").read_text(
        encoding="utf-8"
    )


def confidence_color(status: MatchStatus) -> str:
    return _STATUS_COLOR.get(status, "#6b7280")


def _result_context(result: SourceResult) -> dict[str, Any]:
    evidence = None
    if result.evidence is not None:
        evidence = {
            "title": result.evidence.title,
            "final_url": result.evidence.final_url,
            "final_href": safe_href(result.evidence.final_url),
            "http_status": result.evidence.http_status,
            "content_sha256": result.evidence.content_sha256,
            "screenshot_path": result.evidence.screenshot_path,
            "screenshot_href": safe_local_href(result.evidence.screenshot_path),
            "elapsed_ms": result.evidence.elapsed_ms,
        }
    return {
        "source_name": result.source_name,
        "category": result.category,
        "status": result.status.value,
        "confidence": result.confidence,
        "confidence_color": confidence_color(result.status),
        "profile_url": result.profile_url,
        "profile_href": safe_href(result.profile_url),
        "signals": [{"weight": s.weight, "reason": s.reason} for s in result.signals],
        "evidence": evidence,
    }


def build_context(scan: UsernameScan) -> dict[str, Any]:
    """Assemble the template context for ``scan``."""
    ordered = sorted(
        scan.results,
        key=lambda r: (_SORT_RANK.get(r.status, 9), -r.confidence, r.source_name.lower()),
    )

    ai: dict[str, Any] | None = None
    if scan.verification is not None:
        v = scan.verification
        ai = {
            "provider": v.provider,
            "model": v.model,
            "summary": _truncate(v.summary, _MAX_SUMMARY_CHARS),
            "clusters": [
                {
                    "label": c.label,
                    "members": c.members,
                    "confidence": c.confidence,
                    "rationale": _truncate(c.rationale, _MAX_RATIONALE_CHARS),
                }
                for c in v.clusters
            ],
            "false_positives": [
                {
                    "source_id": f.source_id,
                    "reason": _truncate(f.reason, _MAX_RATIONALE_CHARS),
                    "confidence": f.confidence,
                }
                for f in v.false_positives
            ],
        }

    return {
        "username": scan.username,
        "generated_at": scan.generated_at.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "tool_version": scan.tool_version,
        "catalog_version": scan.catalog_version or "unknown",
        "duration_seconds": scan.duration_seconds,
        "scan_id": scan.scan_id,
        "summary": scan.summary(),
        "results": [_result_context(r) for r in ordered],
        "ai": ai,
    }


def render_html_report(scan: UsernameScan) -> str:
    """Render ``scan`` to an HTML string."""
    try:
        env = Environment(autoescape=select_autoescape(default=True, default_for_string=True))
        template = env.from_string(_template_text())
        return template.render(**build_context(scan))
    except Exception as exc:  # template / IO problems
        raise ReportError(f"failed to render HTML report: {exc}") from exc


def write_html_report(scan: UsernameScan, path: str | Path) -> Path:
    """Render ``scan`` and write it to ``path``, creating parent dirs."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_html_report(scan), encoding="utf-8")
    return out
