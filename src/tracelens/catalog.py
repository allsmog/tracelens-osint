"""Source catalog: the data-driven set of sources TraceLens knows how to check.

The catalog is a versioned JSON document. A bundled catalog ships with the
package; users can point at a custom catalog or layer additional sources on top.
Each entry is validated into a :class:`SourceSpec`, which also knows how to turn
a username into the URL to request and the URL to display.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote

from pydantic import BaseModel, Field, field_validator, model_validator

from tracelens.errors import CatalogError
from tracelens.models import DetectionMethod

_PLACEHOLDER = "{username}"


VALID_METHODS = frozenset({"GET", "HEAD", "POST", "PUT"})


class SourceSpec(BaseModel):
    """Declarative description of one source and how to detect a profile on it."""

    id: str
    name: str
    category: str = "other"
    url_template: str
    display_url_template: str | None = None
    detection: DetectionMethod = DetectionMethod.status_code
    request_method: str = "GET"
    request_payload: dict[str, object] | None = None
    headers: dict[str, str] = Field(default_factory=dict)
    absent_status: tuple[int, ...] = (404,)
    present_markers: tuple[str, ...] = ()
    absent_markers: tuple[str, ...] = ()
    absent_url_markers: tuple[str, ...] = ()
    username_regex: str | None = None
    known_present: str | None = None
    known_absent: str | None = None
    reliability: float = Field(default=1.0, ge=0.0, le=1.0)
    nsfw: bool = False
    tags: tuple[str, ...] = ()
    notes: str | None = None

    @field_validator("display_url_template")
    @classmethod
    def _display_must_have_placeholder(cls, value: str | None) -> str | None:
        if value is not None and _PLACEHOLDER not in value:
            raise ValueError(f"display_url_template must contain {_PLACEHOLDER!r}: {value!r}")
        return value

    @field_validator("request_method", mode="before")
    @classmethod
    def _normalize_method(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.upper()
            if value not in VALID_METHODS:
                raise ValueError(f"request_method must be one of {sorted(VALID_METHODS)}")
        return value

    @model_validator(mode="after")
    def _username_appears_somewhere(self) -> SourceSpec:
        # The username must be substituted somewhere — in the URL (the common
        # case) or in the request payload (POST/PUT lookups that key off a body).
        if _PLACEHOLDER in self.url_template:
            return self
        if self.request_payload is not None and _PLACEHOLDER in json.dumps(self.request_payload):
            return self
        raise ValueError(
            f"{_PLACEHOLDER!r} must appear in url_template or request_payload"
        )

    @model_validator(mode="after")
    def _head_needs_a_body_free_detection(self) -> SourceSpec:
        # A HEAD request returns no body, so it cannot support body-marker
        # ('message') detection — that would match every username.
        if self.request_method == "HEAD" and self.detection == DetectionMethod.message:
            raise ValueError("request_method 'HEAD' is incompatible with 'message' detection")
        return self

    def request_url(self, username: str) -> str:
        """The URL TraceLens actually requests (username percent-encoded)."""
        return self.url_template.replace(_PLACEHOLDER, quote(username, safe=""))

    def display_url(self, username: str) -> str:
        """The human-facing profile URL to show in results and reports."""
        template = self.display_url_template or self.url_template
        return template.replace(_PLACEHOLDER, quote(username, safe=""))


class Catalog(BaseModel):
    """A validated, versioned collection of :class:`SourceSpec` entries."""

    version: str = "0.0.0"
    updated: str | None = None
    description: str | None = None
    sources: list[SourceSpec] = Field(default_factory=list)

    @field_validator("sources")
    @classmethod
    def _unique_ids(cls, sources: list[SourceSpec]) -> list[SourceSpec]:
        seen: set[str] = set()
        for spec in sources:
            if spec.id in seen:
                raise ValueError(f"duplicate source id in catalog: {spec.id!r}")
            seen.add(spec.id)
        return sources

    def __len__(self) -> int:
        return len(self.sources)

    def __iter__(self) -> Iterator[SourceSpec]:  # type: ignore[override]
        return iter(self.sources)

    def get(self, source_id: str) -> SourceSpec:
        for spec in self.sources:
            if spec.id == source_id:
                return spec
        raise CatalogError(f"unknown source id: {source_id!r}")

    def categories(self) -> list[str]:
        return sorted({spec.category for spec in self.sources})

    def tags(self) -> list[str]:
        return sorted({tag for spec in self.sources for tag in spec.tags})

    def select(
        self,
        *,
        ids: list[str] | None = None,
        categories: list[str] | None = None,
        tags: list[str] | None = None,
        min_reliability: float | None = None,
        include_nsfw: bool = False,
    ) -> list[SourceSpec]:
        """Return specs matching the given filters (all filters are ANDed).

        ``ids`` is order-preserving and validates that every requested id exists;
        explicitly named ids are returned regardless of the ``nsfw`` flag.
        NSFW sources are excluded by default unless ``include_nsfw`` is set.
        """
        if ids is not None:
            return [self.get(source_id) for source_id in ids]

        selected = list(self.sources)
        if not include_nsfw:
            selected = [s for s in selected if not s.nsfw]
        if categories is not None:
            wanted = {c.lower() for c in categories}
            selected = [s for s in selected if s.category.lower() in wanted]
        if tags is not None:
            wanted_tags = {t.lower() for t in tags}
            selected = [s for s in selected if wanted_tags & {t.lower() for t in s.tags}]
        if min_reliability is not None:
            selected = [s for s in selected if s.reliability >= min_reliability]
        return selected

    def merge(self, other: Catalog) -> Catalog:
        """Return a new catalog with ``other``'s sources overriding by id."""
        by_id: dict[str, SourceSpec] = {s.id: s for s in self.sources}
        for spec in other.sources:
            by_id[spec.id] = spec
        return Catalog(
            version=other.version or self.version,
            updated=other.updated or self.updated,
            description=self.description,
            sources=list(by_id.values()),
        )


def _parse_catalog(raw: object, *, origin: str) -> Catalog:
    try:
        return Catalog.model_validate(raw)
    except Exception as exc:  # pydantic ValidationError or others
        raise CatalogError(f"invalid catalog ({origin}): {exc}") from exc


def load_bundled_catalog() -> Catalog:
    """Load the catalog that ships with the package."""
    resource = files("tracelens.data").joinpath("sources.json")
    try:
        raw = json.loads(resource.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f"could not read bundled catalog: {exc}") from exc
    return _parse_catalog(raw, origin="bundled")


def load_catalog_file(path: str | Path) -> Catalog:
    """Load a catalog from a JSON file on disk."""
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise CatalogError(f"catalog file not found: {p}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise CatalogError(f"could not read catalog {p}: {exc}") from exc

    # Transparently accept a Sherlock-format data.json.
    from tracelens.sherlock_import import looks_like_sherlock, sherlock_to_catalog

    if looks_like_sherlock(raw):
        return sherlock_to_catalog(raw)
    return _parse_catalog(raw, origin=str(p))


def load_catalog(path: str | Path | None = None) -> Catalog:
    """Load the bundled catalog, optionally merging a custom catalog on top."""
    catalog = load_bundled_catalog()
    if path is not None:
        catalog = catalog.merge(load_catalog_file(path))
    return catalog
