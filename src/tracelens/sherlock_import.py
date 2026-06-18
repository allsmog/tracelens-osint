"""Import a Sherlock ``data.json`` into the TraceLens catalog format.

Sherlock has broad coverage (hundreds of sites). Rather than re-curate all of
them, TraceLens can *consume* a Sherlock site list directly: this converter maps
Sherlock's schema (``errorType``/``errorMsg``/``errorCode``/``regexCheck``/
``urlProbe``/``request_method``/``request_payload``/``headers``/``isNSFW``) onto
:class:`SourceSpec`, so the entire Sherlock catalog runs inside our richer engine
(confidence scoring, evidence capture, challenge detection, verification).

Imported sources are **unvetted by TraceLens** and get a conservative default
reliability; curation remains the bundled catalog's job. Detection markers and
site data originate from the MIT-licensed Sherlock project (see
``THIRD_PARTY_LICENSES.md``).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from tracelens.catalog import Catalog, SourceSpec
from tracelens.errors import CatalogError
from tracelens.logging import get_logger

_logger = get_logger("sherlock_import")

_SLUG_RE = re.compile(r"[^a-z0-9]+")

# Default reliability for imported (unvetted) sources. Below the bundled catalog's
# curated priors but high enough not to be capped to "possible" by default.
DEFAULT_IMPORT_RELIABILITY = 0.75


def _slug(name: str, used: set[str]) -> str:
    base = _SLUG_RE.sub("-", name.strip().lower()).strip("-") or "source"
    slug = base
    i = 2
    while slug in used:
        slug = f"{base}-{i}"
        i += 1
    used.add(slug)
    return slug


def _sherlock_placeholder(value: Any) -> Any:
    """Convert Sherlock's ``{}`` placeholder to TraceLens's ``{username}``."""
    if isinstance(value, str):
        return value.replace("{}", "{username}")
    if isinstance(value, dict):
        return {k: _sherlock_placeholder(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_sherlock_placeholder(v) for v in value]
    return value


def _as_tuple(value: Any) -> tuple[Any, ...]:
    if value is None:
        return ()
    if isinstance(value, (list, tuple)):
        return tuple(value)
    return (value,)


def _pick_detection(error_type: Any) -> str:
    """Sherlock allows a list of error types; pick the most informative one."""
    types = error_type if isinstance(error_type, list) else [error_type]
    if "message" in types:
        return "message"
    if "response_url" in types:
        return "response_url"
    return "status_code"


def looks_like_sherlock(raw: Any) -> bool:
    """Heuristic: a Sherlock data file is a flat map of name -> site info."""
    if not isinstance(raw, dict) or "sources" in raw:
        return False
    for value in raw.values():
        if isinstance(value, dict) and ("url" in value and "errorType" in value):
            return True
    return False


def convert_site(
    name: str,
    info: dict[str, Any],
    *,
    used_ids: set[str],
    default_reliability: float = DEFAULT_IMPORT_RELIABILITY,
) -> SourceSpec | None:
    """Convert one Sherlock site entry into a :class:`SourceSpec` (or ``None``)."""
    url = info.get("url")
    error_type = info.get("errorType")
    if not url or not error_type:
        return None

    detection = _pick_detection(error_type)
    # Note: Sherlock's `errorUrl` is intentionally not imported. TraceLens detects
    # `response_url` sites at runtime by following redirects and comparing the
    # final host+path to the request (see sources._detect_response_url), which
    # needs no precomputed error URL and avoids substring false positives.
    url_template = _sherlock_placeholder(url)

    # Sherlock probes urlProbe (if set) but displays url.
    probe = info.get("urlProbe")
    if probe:
        request_template = _sherlock_placeholder(probe)
        display_template: str | None = url_template
    else:
        request_template = url_template
        display_template = None

    spec_kwargs: dict[str, Any] = {
        "id": _slug(name, used_ids),
        "name": name,
        "category": "other",
        "url_template": request_template,
        "display_url_template": display_template,
        "detection": detection,
        "reliability": default_reliability,
        "known_present": info.get("username_claimed"),
        "nsfw": bool(info.get("isNSFW", False)),
        "tags": tuple(str(t) for t in _as_tuple(info.get("tags"))),
        "notes": "Imported from a Sherlock catalog.",
    }

    if info.get("regexCheck"):
        spec_kwargs["username_regex"] = info["regexCheck"]
    if "errorCode" in info and info["errorCode"] is not None:
        codes = tuple(int(c) for c in _as_tuple(info["errorCode"]))
        if codes:
            spec_kwargs["absent_status"] = codes
    if detection == "message":
        markers = tuple(str(m) for m in _as_tuple(info.get("errorMsg")))
        if not markers:
            # A message-detection site with no markers would match every
            # username (false positives). Skip it rather than import a liar.
            _logger.debug("skipping message site %r: no errorMsg markers", name)
            return None
        spec_kwargs["absent_markers"] = markers
    # Only carry an explicit method (POST/PUT/HEAD); leave the rest on our GET
    # default so evidence capture and challenge detection keep working.
    method = info.get("request_method")
    if method:
        spec_kwargs["request_method"] = method
    if info.get("request_payload") is not None:
        spec_kwargs["request_payload"] = _sherlock_placeholder(info["request_payload"])
    if info.get("headers"):
        spec_kwargs["headers"] = {str(k): str(v) for k, v in info["headers"].items()}

    try:
        return SourceSpec.model_validate(spec_kwargs)
    except Exception as exc:  # skip individual malformed entries, don't fail the import
        _logger.debug("skipping Sherlock site %r: %s", name, exc)
        return None


def sherlock_to_catalog(
    data: dict[str, Any],
    *,
    version: str = "sherlock-import",
    default_reliability: float = DEFAULT_IMPORT_RELIABILITY,
) -> Catalog:
    """Convert a parsed Sherlock ``data.json`` mapping into a :class:`Catalog`."""
    used_ids: set[str] = set()
    specs: list[SourceSpec] = []
    skipped = 0
    for name, info in data.items():
        if not isinstance(info, dict):
            continue
        spec = convert_site(
            name, info, used_ids=used_ids, default_reliability=default_reliability
        )
        if spec is None:
            skipped += 1
            continue
        specs.append(spec)
    _logger.info("imported %d Sherlock sources (%d skipped)", len(specs), skipped)
    return Catalog(
        version=version,
        description="Imported from a Sherlock data.json catalog.",
        sources=specs,
    )


def load_sherlock_file(
    path: str | Path,
    *,
    default_reliability: float = DEFAULT_IMPORT_RELIABILITY,
) -> Catalog:
    """Load and convert a Sherlock ``data.json`` file into a :class:`Catalog`."""
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CatalogError(f"Sherlock catalog not found: {p}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f"could not read Sherlock catalog {p}: {exc}") from exc
    if not isinstance(raw, dict):
        raise CatalogError(f"Sherlock catalog must be a JSON object: {p}")
    return sherlock_to_catalog(raw, default_reliability=default_reliability)
