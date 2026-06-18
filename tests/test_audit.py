from __future__ import annotations

from tracelens.audit import AuditLog


def test_record_and_read(tmp_path) -> None:
    log = AuditLog(tmp_path / "audit.log")
    log.record("scan", actor="alice", target="bob", details={"n": 1})
    log.record("case_create", actor="alice", target="case1")
    events = log.events()
    assert len(events) == 2
    assert events[0].action == "scan"
    assert events[0].details["n"] == 1


def test_filter_by_action_and_actor(tmp_path) -> None:
    log = AuditLog(tmp_path / "audit.log")
    log.record("scan", actor="alice")
    log.record("scan", actor="bob")
    log.record("verify", actor="alice")
    assert len(log.events(action="scan")) == 2
    assert len(log.events(actor="alice")) == 2
    assert len(log.events(action="scan", actor="bob")) == 1


def test_limit(tmp_path) -> None:
    log = AuditLog(tmp_path / "audit.log")
    for i in range(5):
        log.record("scan", target=str(i))
    recent = log.events(limit=2)
    assert [e.target for e in recent] == ["3", "4"]


def test_empty_log(tmp_path) -> None:
    log = AuditLog(tmp_path / "audit.log")
    assert log.events() == []
