"""Case workspace storage (hosted workflow, Milestone 4).

A :class:`CaseStore` is a small SQLite-backed repository for investigations: it
groups subjects (usernames), persists full scans for repeatability and
historical comparison, and tracks status/tags/notes. Each public method opens
its own short-lived connection so the store is safe to share across threads and
async tasks.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from tracelens.errors import CaseNotFoundError, CaseStoreError, ScanNotFoundError
from tracelens.models import Case, CaseStatus, UsernameScan

_SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open',
    subjects TEXT NOT NULL DEFAULT '[]',
    tags TEXT NOT NULL DEFAULT '[]',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS scans (
    id TEXT PRIMARY KEY,
    case_id TEXT,
    username TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    data TEXT NOT NULL,
    FOREIGN KEY (case_id) REFERENCES cases(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_scans_case ON scans(case_id);
CREATE INDEX IF NOT EXISTS idx_scans_username ON scans(username);
"""


class CaseStore:
    """SQLite repository for cases and their scans."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except sqlite3.Error as exc:
            conn.rollback()
            raise CaseStoreError(str(exc)) from exc
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    # --- serialization helpers ------------------------------------------

    @staticmethod
    def _row_to_case(row: sqlite3.Row, scan_ids: list[str]) -> Case:
        return Case(
            id=row["id"],
            name=row["name"],
            description=row["description"],
            status=CaseStatus(row["status"]),
            subjects=json.loads(row["subjects"]),
            tags=json.loads(row["tags"]),
            scan_ids=scan_ids,
            notes=row["notes"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _scan_ids_for(self, conn: sqlite3.Connection, case_id: str) -> list[str]:
        rows = conn.execute(
            "SELECT id FROM scans WHERE case_id = ? ORDER BY generated_at", (case_id,)
        ).fetchall()
        return [r["id"] for r in rows]

    # --- cases ----------------------------------------------------------

    def create_case(
        self,
        name: str,
        *,
        description: str = "",
        subjects: list[str] | None = None,
        tags: list[str] | None = None,
    ) -> Case:
        case = Case(
            name=name,
            description=description,
            subjects=subjects or [],
            tags=tags or [],
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO cases (id, name, description, status, subjects, tags, notes,"
                " created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    case.id,
                    case.name,
                    case.description,
                    case.status.value,
                    json.dumps(case.subjects),
                    json.dumps(case.tags),
                    case.notes,
                    case.created_at.isoformat(),
                    case.updated_at.isoformat(),
                ),
            )
        return case

    def get_case(self, case_id: str) -> Case:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if row is None:
                raise CaseNotFoundError(f"case not found: {case_id}")
            return self._row_to_case(row, self._scan_ids_for(conn, case_id))

    def list_cases(self, *, status: CaseStatus | None = None) -> list[Case]:
        with self._connect() as conn:
            if status is not None:
                rows = conn.execute(
                    "SELECT * FROM cases WHERE status = ? ORDER BY updated_at DESC",
                    (status.value,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM cases ORDER BY updated_at DESC"
                ).fetchall()
            return [self._row_to_case(r, self._scan_ids_for(conn, r["id"])) for r in rows]

    def update_case(
        self,
        case_id: str,
        *,
        name: str | None = None,
        description: str | None = None,
        status: CaseStatus | None = None,
        subjects: list[str] | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
    ) -> Case:
        case = self.get_case(case_id)
        updated = case.model_copy(
            update={
                k: v
                for k, v in {
                    "name": name,
                    "description": description,
                    "status": status,
                    "subjects": subjects,
                    "tags": tags,
                    "notes": notes,
                }.items()
                if v is not None
            }
        )
        updated.updated_at = _now()
        with self._connect() as conn:
            conn.execute(
                "UPDATE cases SET name=?, description=?, status=?, subjects=?, tags=?,"
                " notes=?, updated_at=? WHERE id=?",
                (
                    updated.name,
                    updated.description,
                    updated.status.value,
                    json.dumps(updated.subjects),
                    json.dumps(updated.tags),
                    updated.notes,
                    updated.updated_at.isoformat(),
                    case_id,
                ),
            )
        return self.get_case(case_id)

    def add_subject(self, case_id: str, username: str) -> Case:
        case = self.get_case(case_id)
        if username not in case.subjects:
            case.subjects.append(username)
            return self.update_case(case_id, subjects=case.subjects)
        return case

    def delete_case(self, case_id: str) -> None:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM cases WHERE id = ?", (case_id,))
            if cur.rowcount == 0:
                raise CaseNotFoundError(f"case not found: {case_id}")

    # --- scans ----------------------------------------------------------

    def add_scan(self, scan: UsernameScan, *, case_id: str | None = None) -> str:
        """Persist a scan (optionally linked to a case). Returns the scan id."""
        if case_id is not None:
            self.get_case(case_id)  # validate existence
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO scans (id, case_id, username, generated_at, data)"
                " VALUES (?,?,?,?,?)",
                (
                    scan.scan_id,
                    case_id,
                    scan.username,
                    scan.generated_at.isoformat(),
                    scan.model_dump_json(),
                ),
            )
            if case_id is not None:
                self.add_subject_inline(conn, case_id, scan.username)
        return scan.scan_id

    @staticmethod
    def add_subject_inline(conn: sqlite3.Connection, case_id: str, username: str) -> None:
        row = conn.execute("SELECT subjects FROM cases WHERE id = ?", (case_id,)).fetchone()
        if row is None:
            return
        subjects = json.loads(row["subjects"])
        if username not in subjects:
            subjects.append(username)
            conn.execute(
                "UPDATE cases SET subjects = ?, updated_at = ? WHERE id = ?",
                (json.dumps(subjects), _now().isoformat(), case_id),
            )

    def get_scan(self, scan_id: str) -> UsernameScan:
        with self._connect() as conn:
            row = conn.execute("SELECT data FROM scans WHERE id = ?", (scan_id,)).fetchone()
            if row is None:
                raise ScanNotFoundError(f"scan not found: {scan_id}")
            return UsernameScan.model_validate_json(row["data"])

    def list_scans(
        self, *, case_id: str | None = None, username: str | None = None
    ) -> list[UsernameScan]:
        query = "SELECT data FROM scans"
        clauses: list[str] = []
        params: list[object] = []
        if case_id is not None:
            clauses.append("case_id = ?")
            params.append(case_id)
        if username is not None:
            clauses.append("username = ?")
            params.append(username)
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY generated_at"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [UsernameScan.model_validate_json(r["data"]) for r in rows]

    def latest_scan(self, username: str, *, case_id: str | None = None) -> UsernameScan | None:
        scans = self.list_scans(case_id=case_id, username=username)
        return scans[-1] if scans else None


def _now() -> datetime:
    return datetime.now(UTC)
