from __future__ import annotations

import pytest

from tracelens.cases import CaseStore
from tracelens.errors import CaseNotFoundError, ScanNotFoundError
from tracelens.models import CaseStatus, MatchStatus, SourceResult, UsernameScan


@pytest.fixture
def store(tmp_path) -> CaseStore:
    return CaseStore(tmp_path / "cases.db")


def _scan(username: str = "alice") -> UsernameScan:
    return UsernameScan(
        username=username,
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


def test_create_and_get_case(store: CaseStore) -> None:
    case = store.create_case("Op Nightfall", description="d", tags=["fraud"])
    fetched = store.get_case(case.id)
    assert fetched.name == "Op Nightfall"
    assert fetched.tags == ["fraud"]
    assert fetched.status == CaseStatus.open


def test_get_missing_case_raises(store: CaseStore) -> None:
    with pytest.raises(CaseNotFoundError):
        store.get_case("nope")


def test_update_case(store: CaseStore) -> None:
    case = store.create_case("c")
    updated = store.update_case(case.id, status=CaseStatus.closed, notes="done")
    assert updated.status == CaseStatus.closed
    assert updated.notes == "done"


def test_list_cases(store: CaseStore) -> None:
    store.create_case("a")
    store.create_case("b")
    assert len(store.list_cases()) == 2


def test_add_scan_links_to_case_and_subject(store: CaseStore) -> None:
    case = store.create_case("c")
    scan_id = store.add_scan(_scan("alice"), case_id=case.id)
    fetched = store.get_case(case.id)
    assert scan_id in fetched.scan_ids
    assert "alice" in fetched.subjects
    restored = store.get_scan(scan_id)
    assert restored.username == "alice"


def test_latest_scan(store: CaseStore) -> None:
    case = store.create_case("c")
    store.add_scan(_scan("alice"), case_id=case.id)
    s2 = _scan("alice")
    store.add_scan(s2, case_id=case.id)
    latest = store.latest_scan("alice", case_id=case.id)
    assert latest is not None and latest.scan_id == s2.scan_id


def test_get_missing_scan_raises(store: CaseStore) -> None:
    with pytest.raises(ScanNotFoundError):
        store.get_scan("nope")


def test_delete_case_cascades(store: CaseStore) -> None:
    case = store.create_case("c")
    scan_id = store.add_scan(_scan(), case_id=case.id)
    store.delete_case(case.id)
    with pytest.raises(CaseNotFoundError):
        store.get_case(case.id)
    with pytest.raises(ScanNotFoundError):
        store.get_scan(scan_id)
