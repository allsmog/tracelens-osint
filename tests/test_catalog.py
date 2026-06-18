from __future__ import annotations

import json

import pytest

from tracelens.catalog import (
    Catalog,
    SourceSpec,
    load_bundled_catalog,
    load_catalog,
    load_catalog_file,
)
from tracelens.errors import CatalogError


def test_bundled_catalog_loads() -> None:
    catalog = load_bundled_catalog()
    assert catalog.version
    assert len(catalog) >= 30
    # every source has the required pieces
    for spec in catalog:
        assert spec.id and spec.name
        assert "{username}" in spec.url_template
        assert spec.known_present


def test_request_and_display_url_encoding() -> None:
    spec = SourceSpec(
        id="x",
        name="X",
        url_template="https://x.test/api?u={username}",
        display_url_template="https://x.test/{username}",
    )
    assert spec.request_url("a b") == "https://x.test/api?u=a%20b"
    assert spec.display_url("a b") == "https://x.test/a%20b"
    # display falls back to url_template when not set
    spec2 = SourceSpec(id="y", name="Y", url_template="https://y.test/{username}")
    assert spec2.display_url("z") == "https://y.test/z"


def test_template_requires_placeholder() -> None:
    with pytest.raises(ValueError):
        SourceSpec(id="bad", name="Bad", url_template="https://no-placeholder.test/")


def test_duplicate_ids_rejected() -> None:
    with pytest.raises(ValueError):
        Catalog(
            sources=[
                SourceSpec(id="dup", name="A", url_template="https://a.test/{username}"),
                SourceSpec(id="dup", name="B", url_template="https://b.test/{username}"),
            ]
        )


def test_select_filters(sample_catalog) -> None:
    assert {s.id for s in sample_catalog.select(ids=["github", "vk"])} == {"github", "vk"}
    assert {s.id for s in sample_catalog.select(categories=["social"])} == {"vk", "weak"}
    assert {s.id for s in sample_catalog.select(min_reliability=0.9)} == {
        "github",
        "reddit",
        "keybase",
        "vk",
    }


def test_select_unknown_id_raises(sample_catalog) -> None:
    with pytest.raises(CatalogError):
        sample_catalog.select(ids=["nope"])


def test_merge_overrides_by_id(sample_catalog) -> None:
    override = Catalog(
        version="2.0",
        sources=[
            SourceSpec(
                id="github",
                name="GitHub (overridden)",
                url_template="https://gh2.test/{username}",
            )
        ],
    )
    merged = sample_catalog.merge(override)
    assert merged.version == "2.0"
    assert merged.get("github").name == "GitHub (overridden)"
    assert len(merged) == len(sample_catalog)


def test_load_catalog_file_and_merge(tmp_path, sample_catalog) -> None:
    custom = {
        "version": "9.9",
        "sources": [
            {"id": "extra", "name": "Extra", "url_template": "https://extra.test/{username}"}
        ],
    }
    path = tmp_path / "custom.json"
    path.write_text(json.dumps(custom))
    loaded = load_catalog_file(path)
    assert loaded.get("extra").name == "Extra"

    merged = load_catalog(path)
    assert merged.get("extra").name == "Extra"
    assert merged.get("github")  # bundled still present


def test_bad_catalog_file_raises(tmp_path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    with pytest.raises(CatalogError):
        load_catalog_file(bad)
    with pytest.raises(CatalogError):
        load_catalog_file(tmp_path / "missing.json")
