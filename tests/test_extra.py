from __future__ import annotations

import httpx
import respx
from typer.testing import CliRunner

from tracelens.cases import CaseStore
from tracelens.cli import app
from tracelens.config import get_settings
from tracelens.models import (
    EvidenceSignal,
    HealthReport,
    MatchStatus,
    SignalCategory,
    SourceHealth,
    SourceResult,
    UsernameScan,
)
from tracelens.scanner import scan_username

runner = CliRunner()


def _stub_scan_with_signal():
    async def _scan(value: str, **kwargs) -> UsernameScan:
        result = SourceResult(
            source_id="github",
            source_name="GitHub",
            profile_url=f"https://github.com/{value}",
            status=MatchStatus.found,
            confidence=0.9,
            signals=[
                EvidenceSignal(
                    name="http_200",
                    weight=0.35,
                    reason="Profile URL returned 200.",
                    category=SignalCategory.http,
                )
            ],
        )
        return UsernameScan(username=value, results=[result], duration_seconds=0.01)

    return _scan


def test_username_verify_and_confidence(monkeypatch, settings) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan_with_signal())
    result = runner.invoke(
        app, ["username", "alice", "--sources", "github", "--verify", "--no-ai", "--confidence"]
    )
    assert result.exit_code == 0
    assert "AI verification" in result.stdout
    assert "Profile URL returned 200" in result.stdout


def test_cli_health(monkeypatch, settings) -> None:
    async def fake_health(**kwargs) -> HealthReport:
        return HealthReport(
            results=[
                SourceHealth(
                    source_id="github",
                    source_name="GitHub",
                    healthy=True,
                    detail="ok",
                    latency_ms=10,
                )
            ]
        )

    monkeypatch.setattr("tracelens.health.run_health_checks", fake_health)
    result = runner.invoke(app, ["health"])
    assert result.exit_code == 0
    assert "GitHub" in result.stdout
    assert "healthy" in result.stdout


def test_cli_health_json(monkeypatch, settings) -> None:
    async def fake_health(**kwargs) -> HealthReport:
        return HealthReport(results=[])

    monkeypatch.setattr("tracelens.health.run_health_checks", fake_health)
    result = runner.invoke(app, ["health", "--json"])
    assert result.exit_code == 0
    assert "results" in result.stdout


def test_cli_case_scan(monkeypatch, settings) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan_with_signal())
    store = CaseStore(get_settings().cases_db_path)
    case = store.create_case("Op")
    result = runner.invoke(app, ["case", "scan", case.id, "alice"])
    assert result.exit_code == 0
    assert "Attached scan" in result.stdout
    assert store.list_scans(case_id=case.id)


def test_cli_case_show_and_delete(settings) -> None:
    store = CaseStore(get_settings().cases_db_path)
    case = store.create_case("Op Show", description="desc")
    shown = runner.invoke(app, ["case", "show", case.id])
    assert shown.exit_code == 0
    assert "Op Show" in shown.stdout
    deleted = runner.invoke(app, ["case", "delete", case.id])
    assert deleted.exit_code == 0


def test_cli_schedule_run_due(monkeypatch, settings) -> None:
    async def fake_run_due(*args, **kwargs):
        return []

    monkeypatch.setattr("tracelens.scheduler.run_due_schedules", fake_run_due)
    result = runner.invoke(app, ["schedule", "run-due"])
    assert result.exit_code == 0
    assert "No schedules were due" in result.stdout


def test_cli_cache_clear(settings) -> None:
    result = runner.invoke(app, ["cache", "clear"])
    assert result.exit_code == 0
    assert "Cleared" in result.stdout


@respx.mock
async def test_scan_persistent_error(sample_catalog, settings) -> None:
    respx.get("https://github.test/u").mock(side_effect=httpx.ConnectError("down"))
    scan = await scan_username(
        "u", catalog=sample_catalog, settings=settings, sources=["github"]
    )
    assert scan.results[0].status == MatchStatus.error
