"""Scheduled re-checks / monitoring (hosted workflow, Milestone 4).

A :class:`ScheduleStore` persists monitors — "re-scan this username every N
seconds" — and :func:`run_due_schedules` executes the ones that are due,
persisting each new scan, diffing it against the previous one, and recording an
audit entry. :func:`run_scheduler_loop` drives this on an interval for a daemon.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, Field

from tracelens.audit import AuditLog
from tracelens.cases import CaseStore
from tracelens.config import Settings, get_settings
from tracelens.diff import ScanDiff, diff_scans
from tracelens.errors import CaseStoreError
from tracelens.logging import get_logger
from tracelens.models import UsernameScan
from tracelens.scanner import scan_username

_logger = get_logger("scheduler")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL DEFAULT '',
    username TEXT NOT NULL,
    sources TEXT,
    categories TEXT,
    case_id TEXT,
    interval_seconds INTEGER NOT NULL,
    next_run_at TEXT NOT NULL,
    last_run_at TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
"""


def _now() -> datetime:
    return datetime.now(UTC)


def _new_id() -> str:
    from uuid import uuid4

    return uuid4().hex


class Schedule(BaseModel):
    id: str = Field(default_factory=_new_id)
    label: str = ""
    username: str
    sources: list[str] | None = None
    categories: list[str] | None = None
    case_id: str | None = None
    interval_seconds: int = Field(ge=1)
    next_run_at: datetime
    last_run_at: datetime | None = None
    active: bool = True
    created_at: datetime = Field(default_factory=_now)


class RecheckResult(BaseModel):
    schedule_id: str
    username: str
    scan_id: str
    diff: ScanDiff | None = None
    ran_at: datetime = Field(default_factory=_now)


class ScheduleStore:
    """SQLite repository for monitoring schedules."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise CaseStoreError(str(exc)) from exc
        finally:
            conn.close()

    @staticmethod
    def _row_to_schedule(row: sqlite3.Row) -> Schedule:
        return Schedule(
            id=row["id"],
            label=row["label"],
            username=row["username"],
            sources=json.loads(row["sources"]) if row["sources"] else None,
            categories=json.loads(row["categories"]) if row["categories"] else None,
            case_id=row["case_id"],
            interval_seconds=row["interval_seconds"],
            next_run_at=datetime.fromisoformat(row["next_run_at"]),
            last_run_at=datetime.fromisoformat(row["last_run_at"]) if row["last_run_at"] else None,
            active=bool(row["active"]),
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def create(
        self,
        username: str,
        interval_seconds: int,
        *,
        sources: list[str] | None = None,
        categories: list[str] | None = None,
        case_id: str | None = None,
        label: str = "",
        first_run_at: datetime | None = None,
    ) -> Schedule:
        schedule = Schedule(
            username=username,
            interval_seconds=interval_seconds,
            sources=sources,
            categories=categories,
            case_id=case_id,
            label=label,
            next_run_at=first_run_at or _now(),
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO schedules (id, label, username, sources, categories, case_id,"
                " interval_seconds, next_run_at, last_run_at, active, created_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    schedule.id,
                    schedule.label,
                    schedule.username,
                    json.dumps(schedule.sources) if schedule.sources else None,
                    json.dumps(schedule.categories) if schedule.categories else None,
                    schedule.case_id,
                    schedule.interval_seconds,
                    schedule.next_run_at.isoformat(),
                    None,
                    int(schedule.active),
                    schedule.created_at.isoformat(),
                ),
            )
        return schedule

    def get(self, schedule_id: str) -> Schedule | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM schedules WHERE id = ?", (schedule_id,)
            ).fetchone()
            return self._row_to_schedule(row) if row else None

    def list_schedules(self, *, active_only: bool = False) -> list[Schedule]:
        query = "SELECT * FROM schedules"
        if active_only:
            query += " WHERE active = 1"
        query += " ORDER BY next_run_at"
        with self._connect() as conn:
            return [self._row_to_schedule(r) for r in conn.execute(query).fetchall()]

    def due(self, *, now: datetime | None = None) -> list[Schedule]:
        now = now or _now()
        return [s for s in self.list_schedules(active_only=True) if s.next_run_at <= now]

    def set_active(self, schedule_id: str, active: bool) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE schedules SET active = ? WHERE id = ?",
                (int(active), schedule_id),
            )

    def delete(self, schedule_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM schedules WHERE id = ?", (schedule_id,))

    def mark_ran(self, schedule_id: str, *, ran_at: datetime | None = None) -> None:
        ran_at = ran_at or _now()
        schedule = self.get(schedule_id)
        if schedule is None:
            return
        next_run = ran_at + timedelta(seconds=schedule.interval_seconds)
        with self._connect() as conn:
            conn.execute(
                "UPDATE schedules SET last_run_at = ?, next_run_at = ? WHERE id = ?",
                (ran_at.isoformat(), next_run.isoformat(), schedule_id),
            )


async def run_due_schedules(
    store: ScheduleStore,
    *,
    case_store: CaseStore | None = None,
    audit: AuditLog | None = None,
    settings: Settings | None = None,
    now: datetime | None = None,
    actor: str = "scheduler",
) -> list[RecheckResult]:
    """Execute all due schedules and return one :class:`RecheckResult` each."""
    settings = settings or get_settings()
    due = store.due(now=now)
    results: list[RecheckResult] = []

    for schedule in due:
        previous: UsernameScan | None = None
        if case_store is not None:
            previous = case_store.latest_scan(schedule.username, case_id=schedule.case_id)

        scan = await scan_username(
            schedule.username,
            sources=schedule.sources,
            categories=schedule.categories,
            settings=settings,
        )

        if case_store is not None:
            case_store.add_scan(scan, case_id=schedule.case_id)

        scan_diff = diff_scans(previous, scan) if previous is not None else None
        store.mark_ran(schedule.id, ran_at=now)

        if audit is not None:
            audit.record(
                "recheck",
                actor=actor,
                target=schedule.username,
                details={
                    "schedule_id": schedule.id,
                    "scan_id": scan.scan_id,
                    "summary": scan.summary(),
                    "changes": len(scan_diff.changes) if scan_diff else 0,
                },
            )

        results.append(
            RecheckResult(
                schedule_id=schedule.id,
                username=schedule.username,
                scan_id=scan.scan_id,
                diff=scan_diff,
            )
        )
        _logger.info(
            "recheck %s: %s (%d change(s))",
            schedule.username,
            scan.summary(),
            len(scan_diff.changes) if scan_diff else 0,
        )

    return results


async def run_scheduler_loop(
    store: ScheduleStore,
    *,
    case_store: CaseStore | None = None,
    audit: AuditLog | None = None,
    settings: Settings | None = None,
    poll_interval: float = 60.0,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Run due schedules on a fixed poll interval until ``stop_event`` is set."""
    stop_event = stop_event or asyncio.Event()
    _logger.info("scheduler loop started (poll every %.0fs)", poll_interval)
    while not stop_event.is_set():
        try:
            await run_due_schedules(
                store, case_store=case_store, audit=audit, settings=settings
            )
        except Exception as exc:  # a single bad cycle must not kill the daemon
            _logger.exception("scheduler cycle failed: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
        except TimeoutError:
            continue
    _logger.info("scheduler loop stopped")
