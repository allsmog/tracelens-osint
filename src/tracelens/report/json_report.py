"""JSON report serialization.

A scan is already a Pydantic model, so JSON export is mostly a thin, stable
wrapper around ``model_dump`` — but having an explicit module keeps the on-disk
contract in one place and gives us a single point to evolve it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tracelens.models import UsernameScan


def scan_to_dict(scan: UsernameScan) -> dict[str, Any]:
    """Return the JSON-serializable dict form of a scan."""
    return scan.model_dump(mode="json")


def scan_to_json(scan: UsernameScan, *, indent: int | None = 2) -> str:
    """Serialize a scan to a JSON string."""
    return json.dumps(scan_to_dict(scan), indent=indent, ensure_ascii=False)


def write_json_report(scan: UsernameScan, path: str | Path, *, indent: int | None = 2) -> Path:
    """Write a scan as JSON to ``path``, creating parent dirs."""
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(scan_to_json(scan, indent=indent), encoding="utf-8")
    return out


def load_scan(path: str | Path) -> UsernameScan:
    """Load a previously written JSON scan back into a model."""
    raw = Path(path).read_text(encoding="utf-8")
    return UsernameScan.model_validate_json(raw)
