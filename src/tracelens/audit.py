"""Audit logging (hosted workflow, Milestone 4).

An append-only JSON-lines log of meaningful actions (scans run, cases created,
re-checks fired, API calls). It is intentionally simple and tamper-evident by
being append-only; each line is one self-contained :class:`AuditEvent`.
"""

from __future__ import annotations

import threading
from pathlib import Path

from tracelens.models import AuditEvent


class AuditLog:
    """Append-only audit log backed by a JSON-lines file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def record(
        self,
        action: str,
        *,
        actor: str = "system",
        target: str | None = None,
        details: dict[str, object] | None = None,
    ) -> AuditEvent:
        """Append an event to the log and return it."""
        event = AuditEvent(
            actor=actor,
            action=action,
            target=target,
            details=details or {},
        )
        line = event.model_dump_json()
        with self._lock, self.path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
        return event

    def events(
        self,
        *,
        limit: int | None = None,
        action: str | None = None,
        actor: str | None = None,
    ) -> list[AuditEvent]:
        """Return logged events (most recent last), optionally filtered."""
        if not self.path.exists():
            return []
        results: list[AuditEvent] = []
        with self.path.open("r", encoding="utf-8") as fh:
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    event = AuditEvent.model_validate_json(raw)
                except ValueError:
                    continue
                if action is not None and event.action != action:
                    continue
                if actor is not None and event.actor != actor:
                    continue
                results.append(event)
        if limit is not None:
            return results[-limit:]
        return results
