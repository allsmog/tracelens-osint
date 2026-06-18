from __future__ import annotations

import pytest
from typer.testing import CliRunner

from tracelens.cli import app
from tracelens.models import MatchStatus, SourceResult, UsernameScan
from tracelens.report import write_json_report

runner = CliRunner()


def _stub_scan():
    async def _scan(value: str, **kwargs) -> UsernameScan:
        progress = kwargs.get("progress")
        result = SourceResult(
            source_id="github",
            source_name="GitHub",
            profile_url=f"https://github.com/{value}",
            status=MatchStatus.found,
            confidence=0.9,
        )
        if progress:
            progress(result)
        return UsernameScan(username=value, results=[result], duration_seconds=0.01)

    return _scan


def test_version() -> None:
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert "TraceLens" in result.stdout


def test_sources_command() -> None:
    result = runner.invoke(app, ["sources"])
    assert result.exit_code == 0
    assert "github" in result.stdout.lower()


def test_sources_json() -> None:
    result = runner.invoke(app, ["sources", "--json", "--category", "development"])
    assert result.exit_code == 0
    assert "github" in result.stdout


def test_username_scan(monkeypatch, settings) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    result = runner.invoke(app, ["username", "alice", "--sources", "github"])
    assert result.exit_code == 0
    assert "alice" in result.stdout
    assert "found" in result.stdout.lower()


def test_username_scan_json(monkeypatch, settings) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    result = runner.invoke(app, ["username", "alice", "--json", "--sources", "github"])
    assert result.exit_code == 0
    assert '"username"' in result.stdout


def test_username_scan_writes_report(monkeypatch, settings, tmp_path) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    out = tmp_path / "r.html"
    json_out = tmp_path / "r.json"
    result = runner.invoke(
        app,
        [
            "username", "alice", "--sources", "github",
            "--report", str(out), "--json-out", str(json_out),
        ],
    )
    assert result.exit_code == 0
    assert out.exists()
    assert json_out.exists()


def test_cache_info(settings) -> None:
    result = runner.invoke(app, ["cache", "info"])
    assert result.exit_code == 0
    assert "Cache dir" in result.stdout


def test_report_and_diff_roundtrip(tmp_path) -> None:
    old = UsernameScan(
        username="u",
        results=[
            SourceResult(
                source_id="a",
                source_name="A",
                profile_url="https://a/u",
                status=MatchStatus.rejected,
                confidence=0.1,
            )
        ],
    )
    new = UsernameScan(
        username="u",
        results=[
            SourceResult(
                source_id="a",
                source_name="A",
                profile_url="https://a/u",
                status=MatchStatus.found,
                confidence=0.9,
            )
        ],
    )
    old_path = tmp_path / "old.json"
    new_path = tmp_path / "new.json"
    write_json_report(old, old_path)
    write_json_report(new, new_path)

    html_out = tmp_path / "r.html"
    r1 = runner.invoke(app, ["report", str(new_path), "--report", str(html_out)])
    assert r1.exit_code == 0
    assert html_out.exists()

    r2 = runner.invoke(app, ["diff", str(old_path), str(new_path)])
    assert r2.exit_code == 0
    assert "appeared" in r2.stdout


def test_case_create_and_list(settings) -> None:
    created = runner.invoke(app, ["case", "create", "Op X", "--tags", "fraud"])
    assert created.exit_code == 0
    listed = runner.invoke(app, ["case", "list"])
    assert "Op X" in listed.stdout


def test_schedule_add_list_remove(settings) -> None:
    added = runner.invoke(
        app, ["schedule", "add", "alice", "--interval", "60", "--sources", "github"]
    )
    assert added.exit_code == 0
    listed = runner.invoke(app, ["schedule", "list"])
    assert "alice" in listed.stdout


def test_schedule_interval_too_low(settings) -> None:
    result = runner.invoke(app, ["schedule", "add", "alice", "--interval", "5"])
    assert result.exit_code == 1


@pytest.mark.parametrize("bad", [["username", "alice", "--sources", "nonexistent"]])
def test_username_unknown_source_fails(bad, settings) -> None:
    result = runner.invoke(app, bad)
    assert result.exit_code == 1
