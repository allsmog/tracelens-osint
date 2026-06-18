from __future__ import annotations

import json

from typer.testing import CliRunner

from tracelens.cli import app
from tracelens.models import MatchStatus, SourceResult, UsernameScan

runner = CliRunner()


def _stub_scan():
    async def _scan(value: str, **kwargs) -> UsernameScan:
        return UsernameScan(
            username=value,
            results=[
                SourceResult(
                    source_id="github",
                    source_name="GitHub",
                    profile_url=f"https://github.com/{value}",
                    status=MatchStatus.found,
                    confidence=0.9,
                )
            ],
            duration_seconds=0.01,
        )

    return _scan


def test_suffix_path_sanitizes_traversal() -> None:
    from pathlib import Path

    from tracelens.cli import _suffix_path

    # A username-derived suffix can never inject path separators or traversal.
    out = _suffix_path(Path("/tmp/reports/r.json"), "../../etc/passwd")
    assert out.parent == Path("/tmp/reports")
    assert ".." not in out.name
    assert "/" not in out.name


def test_username_csv_output(monkeypatch, settings, tmp_path) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    out = tmp_path / "r.csv"
    result = runner.invoke(app, ["username", "alice", "--sources", "github", "--csv", str(out)])
    assert result.exit_code == 0
    assert out.exists()
    assert "github" in out.read_text()


def test_username_variants_expand(monkeypatch, settings, tmp_path) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    out = tmp_path / "v.json"
    result = runner.invoke(
        app, ["username", "a{?}b", "--sources", "github", "--json-out", str(out)]
    )
    assert result.exit_code == 0
    # three variants -> three suffixed files
    assert (tmp_path / "v-a_b.json").exists()
    assert (tmp_path / "v-a-b.json").exists()
    assert (tmp_path / "v-a.b.json").exists()


def test_username_nsfw_flag_accepted(monkeypatch, settings) -> None:
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    result = runner.invoke(app, ["username", "alice", "--sources", "github", "--nsfw"])
    assert result.exit_code == 0


def test_import_sherlock_command(tmp_path) -> None:
    sherlock_data = {
        "GitHub": {
            "errorType": "status_code",
            "url": "https://github.com/{}",
            "username_claimed": "blue",
        },
        "Reddit": {
            "errorType": "message",
            "errorMsg": "nobody goes by that name",
            "url": "https://reddit.com/user/{}",
            "username_claimed": "spez",
        },
    }
    data_file = tmp_path / "data.json"
    data_file.write_text(json.dumps(sherlock_data))
    out = tmp_path / "catalog.json"
    result = runner.invoke(app, ["import-sherlock", str(data_file), "-o", str(out)])
    assert result.exit_code == 0
    assert out.exists()
    converted = json.loads(out.read_text())
    assert {s["id"] for s in converted["sources"]} == {"github", "reddit"}


def test_scan_with_sherlock_catalog(monkeypatch, settings, tmp_path) -> None:
    # --catalog should auto-detect and accept a Sherlock-format file.
    monkeypatch.setattr("tracelens.scanner.scan_username", _stub_scan())
    sherlock_data = {
        "GitHub": {
            "errorType": "status_code",
            "url": "https://github.com/{}",
            "username_claimed": "blue",
        }
    }
    cat_file = tmp_path / "sherlock.json"
    cat_file.write_text(json.dumps(sherlock_data))
    result = runner.invoke(
        app, ["sources", "--catalog", str(cat_file)]
    )
    assert result.exit_code == 0
    assert "github" in result.stdout.lower()
