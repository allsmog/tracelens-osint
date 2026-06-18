from __future__ import annotations

from tracelens.models import (
    MatchStatus,
    PageEvidence,
    SourceResult,
    UsernameScan,
    VerificationReport,
)
from tracelens.report import (
    load_scan,
    render_html_report,
    scan_to_json,
    write_html_report,
    write_json_report,
)


def _scan(username: str = "alice") -> UsernameScan:
    return UsernameScan(
        username=username,
        results=[
            SourceResult(
                source_id="github",
                source_name="GitHub",
                category="development",
                profile_url="https://github.com/alice",
                status=MatchStatus.found,
                confidence=0.85,
                evidence=PageEvidence(
                    requested_url="https://github.com/alice",
                    final_url="https://github.com/alice",
                    title="alice",
                    content_sha256="abc123",
                ),
            )
        ],
        catalog_version="1.0.0",
        duration_seconds=1.23,
    )


def test_render_html_contains_subject() -> None:
    html = render_html_report(_scan())
    assert "alice" in html
    assert "GitHub" in html
    assert "TraceLens report" in html


def test_html_escapes_injection() -> None:
    scan = _scan(username="<script>alert(1)</script>")
    html = render_html_report(scan)
    assert "<script>alert(1)</script>" not in html
    assert "&lt;script&gt;" in html


def test_html_neutralizes_javascript_url() -> None:
    # A malicious/imported catalog can produce a javascript: profile URL.
    scan = UsernameScan(
        username="alice",
        results=[
            SourceResult(
                source_id="evil",
                source_name="Evil",
                profile_url="javascript:alert(document.domain)//alice",
                status=MatchStatus.found,
                confidence=0.9,
            )
        ],
    )
    html = render_html_report(scan)
    assert 'href="javascript:' not in html
    # the suspicious URL is still shown (as inert escaped text) for transparency
    assert "javascript:alert" in html


def test_html_neutralizes_javascript_final_url() -> None:
    scan = _scan()
    scan.results[0].evidence.final_url = "javascript:alert(1)"
    html = render_html_report(scan)
    assert 'href="javascript:' not in html


def test_html_truncates_huge_summary() -> None:
    scan = _scan()
    scan.verification = VerificationReport(summary="A" * 50_000, provider="heuristic")
    html = render_html_report(scan)
    assert "truncated" in html
    assert "A" * 50_000 not in html


def test_html_renders_verification() -> None:
    scan = _scan()
    scan.verification = VerificationReport(
        summary="Looks consistent.",
        provider="heuristic",
    )
    html = render_html_report(scan)
    assert "AI verification" in html
    assert "Looks consistent." in html


def test_json_roundtrip(tmp_path) -> None:
    scan = _scan()
    path = tmp_path / "scan.json"
    write_json_report(scan, path)
    restored = load_scan(path)
    assert restored.username == "alice"
    assert restored.results[0].confidence == 0.85
    assert "alice" in scan_to_json(scan)


def test_write_html_report(tmp_path) -> None:
    out = write_html_report(_scan(), tmp_path / "r.html")
    assert out.exists()
    assert out.read_text().startswith("<!doctype html>")
