"""Shared test fixtures and helpers."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
import pytest

from tracelens.catalog import Catalog, SourceSpec
from tracelens.config import Settings, get_settings, reset_settings_cache


@pytest.fixture
def settings(tmp_path, monkeypatch) -> Iterator[Settings]:
    """Test settings: tmp dirs, caching/rate-limiting/retries disabled, no API key."""
    monkeypatch.setenv("TRACELENS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TRACELENS_CACHE_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("TRACELENS_CACHE_ENABLED", "false")
    monkeypatch.setenv("TRACELENS_RATE_LIMIT_PER_HOST", "0")
    monkeypatch.setenv("TRACELENS_MAX_RETRIES", "0")
    monkeypatch.setenv("TRACELENS_API_RATE_LIMIT_PER_MINUTE", "0")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("TRACELENS_ANTHROPIC_API_KEY", raising=False)
    reset_settings_cache()
    yield get_settings()
    reset_settings_cache()


@pytest.fixture
def sample_catalog() -> Catalog:
    """A small catalog exercising every detection method."""
    return Catalog(
        version="test-1.0",
        sources=[
            SourceSpec(
                id="github",
                name="GitHub",
                category="development",
                url_template="https://github.test/{username}",
                detection="status_code",
                known_present="present",
            ),
            SourceSpec(
                id="reddit",
                name="Reddit",
                category="community",
                url_template="https://reddit.test/user/{username}",
                detection="message",
                absent_markers=["nobody goes by that name"],
                known_present="present",
            ),
            SourceSpec(
                id="keybase",
                name="Keybase",
                category="development",
                url_template="https://keybase.test/api?u={username}",
                display_url_template="https://keybase.test/{username}",
                detection="message",
                present_markers=['"name": "OK"'],
                absent_markers=["NOT_FOUND"],
                known_present="present",
            ),
            SourceSpec(
                id="vk",
                name="VK",
                category="social",
                url_template="https://vk.test/{username}",
                detection="response_url",
                absent_url_markers=["404.php"],
                known_present="present",
            ),
            SourceSpec(
                id="weak",
                name="WeakSource",
                category="social",
                url_template="https://weak.test/{username}",
                detection="status_code",
                reliability=0.4,
                known_present="present",
            ),
        ],
    )


def make_response(
    url: str,
    status_code: int = 200,
    *,
    text: str = "",
    headers: dict[str, str] | None = None,
    final_url: str | None = None,
) -> httpx.Response:
    """Build a standalone httpx.Response with an attached request for unit tests."""
    request = httpx.Request("GET", url)
    response = httpx.Response(
        status_code,
        text=text,
        headers=headers or {},
        request=request,
    )
    if final_url is not None:
        response = httpx.Response(
            status_code,
            text=text,
            headers=headers or {},
            request=httpx.Request("GET", final_url),
        )
    return response
