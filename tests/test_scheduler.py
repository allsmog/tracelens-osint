from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import respx

from tracelens.audit import AuditLog
from tracelens.cases import CaseStore
from tracelens.scheduler import ScheduleStore, run_due_schedules


def test_create_list_delete(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "s.db")
    sched = store.create("alice", 60, sources=["github"], label="watch")
    assert store.get(sched.id) is not None
    assert len(store.list_schedules()) == 1
    store.delete(sched.id)
    assert store.get(sched.id) is None


def test_due_and_mark_ran(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "s.db")
    past = datetime.now(UTC) - timedelta(seconds=10)
    sched = store.create("alice", 60, first_run_at=past)
    assert [s.id for s in store.due()] == [sched.id]
    store.mark_ran(sched.id)
    # next_run is now in the future -> no longer due
    assert store.due() == []


def test_set_active(tmp_path) -> None:
    store = ScheduleStore(tmp_path / "s.db")
    past = datetime.now(UTC) - timedelta(seconds=10)
    sched = store.create("alice", 60, first_run_at=past)
    store.set_active(sched.id, False)
    assert store.due() == []


@respx.mock
async def test_run_due_schedules(tmp_path, settings) -> None:
    respx.get("https://github.com/monitored").mock(
        return_value=httpx.Response(200, text="<title>monitored</title>")
    )
    respx.route().mock(return_value=httpx.Response(404))

    store = ScheduleStore(tmp_path / "s.db")
    case_store = CaseStore(tmp_path / "cases.db")
    audit = AuditLog(tmp_path / "audit.log")
    past = datetime.now(UTC) - timedelta(seconds=10)
    store.create("monitored", 60, sources=["github"], first_run_at=past)

    results = await run_due_schedules(
        store, case_store=case_store, audit=audit, settings=settings
    )
    assert len(results) == 1
    assert results[0].username == "monitored"
    # scan persisted and audited
    assert case_store.latest_scan("monitored") is not None
    assert any(e.action == "recheck" for e in audit.events())
    # no longer due after running
    assert store.due() == []
