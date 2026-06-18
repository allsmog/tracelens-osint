from __future__ import annotations

import importlib.util

import pytest

from tracelens.errors import DependencyMissingError
from tracelens.models import MatchStatus, SourceResult, UsernameScan
from tracelens.report import write_xlsx_report

_HAS_OPENPYXL = importlib.util.find_spec("openpyxl") is not None


def _scan() -> UsernameScan:
    return UsernameScan(
        username="alice",
        results=[
            SourceResult(
                source_id="github",
                source_name="GitHub",
                profile_url="https://github.com/alice",
                status=MatchStatus.found,
                confidence=0.9,
            )
        ],
    )


@pytest.mark.skipif(_HAS_OPENPYXL, reason="openpyxl is installed")
def test_xlsx_without_openpyxl_raises(tmp_path) -> None:
    with pytest.raises(DependencyMissingError) as exc:
        write_xlsx_report(_scan(), tmp_path / "r.xlsx")
    assert "xlsx" in str(exc.value)


@pytest.mark.skipif(not _HAS_OPENPYXL, reason="openpyxl not installed")
def test_xlsx_writes_when_available(tmp_path) -> None:
    out = write_xlsx_report(_scan(), tmp_path / "r.xlsx")
    assert out.exists() and out.stat().st_size > 0
