from __future__ import annotations

import importlib.util

import pytest

from tracelens.errors import DependencyMissingError
from tracelens.screenshots import capture_screenshot, screenshots_available

_HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


def test_screenshots_available_reflects_install() -> None:
    assert screenshots_available() == _HAS_PLAYWRIGHT


@pytest.mark.skipif(_HAS_PLAYWRIGHT, reason="playwright is installed")
async def test_capture_without_playwright_raises(tmp_path) -> None:
    with pytest.raises(DependencyMissingError) as exc:
        await capture_screenshot("https://example.com", tmp_path / "x.png")
    assert "screenshots" in str(exc.value)
