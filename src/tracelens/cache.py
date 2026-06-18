"""Filesystem result cache.

Caches per-``(source, username)`` :class:`SourceResult` objects with a TTL so
repeat scans reuse recent, unexpired results instead of re-hitting every site.
Entries are JSON files keyed by a hash of the source id and username; writes are
atomic (temp file + ``os.replace``). A disabled cache is a no-op so callers can
use one unconditionally.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path

from tracelens.errors import CacheError
from tracelens.logging import get_logger
from tracelens.models import SourceResult

_logger = get_logger("cache")


class ResultCache:
    """A simple, TTL-bounded on-disk cache of source results."""

    def __init__(
        self,
        directory: str | Path,
        *,
        ttl_seconds: int = 86_400,
        enabled: bool = True,
    ) -> None:
        self.directory = Path(directory)
        self.ttl_seconds = ttl_seconds
        self.enabled = enabled

    def _key(self, source_id: str, username: str) -> str:
        # Use the exact username — many sources are case-sensitive, so lowering
        # here would let a cached "johndoe" result poison a lookup for "JohnDoe".
        return hashlib.sha256(f"{source_id}\x00{username}".encode()).hexdigest()

    def _path(self, source_id: str, username: str) -> Path:
        return self.directory / "results" / f"{self._key(source_id, username)}.json"

    def get(self, source_id: str, username: str) -> SourceResult | None:
        """Return a cached result if present and unexpired, else ``None``."""
        if not self.enabled:
            return None
        path = self._path(source_id, username)
        if not path.exists():
            return None
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

        cached_at = payload.get("cached_at", 0)
        if self.ttl_seconds and (time.time() - cached_at) > self.ttl_seconds:
            return None
        try:
            result = SourceResult.model_validate(payload["result"])
        except Exception:  # corrupt / schema drift -> treat as a miss
            return None
        result.from_cache = True
        return result

    def set(self, source_id: str, username: str, result: SourceResult) -> None:
        """Store a result. Errors are logged, not raised — caching is best-effort."""
        if not self.enabled:
            return
        path = self._path(source_id, username)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "cached_at": time.time(),
                "result": result.model_dump(mode="json"),
            }
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload), encoding="utf-8")
            os.replace(tmp, path)
        except OSError as exc:
            _logger.debug("cache write failed for %s/%s: %s", source_id, username, exc)

    def clear(self) -> int:
        """Delete all cached results. Returns the number of entries removed."""
        results_dir = self.directory / "results"
        if not results_dir.exists():
            return 0
        removed = 0
        try:
            for entry in results_dir.glob("*.json"):
                entry.unlink(missing_ok=True)
                removed += 1
        except OSError as exc:
            raise CacheError(f"could not clear cache: {exc}") from exc
        return removed

    def purge_expired(self) -> int:
        """Delete only expired entries. Returns the number removed."""
        results_dir = self.directory / "results"
        if not results_dir.exists() or not self.ttl_seconds:
            return 0
        now = time.time()
        removed = 0
        for entry in results_dir.glob("*.json"):
            try:
                payload = json.loads(entry.read_text(encoding="utf-8"))
                if (now - payload.get("cached_at", 0)) > self.ttl_seconds:
                    entry.unlink(missing_ok=True)
                    removed += 1
            except (OSError, json.JSONDecodeError):
                entry.unlink(missing_ok=True)
                removed += 1
        return removed
