"""Optional screenshot capture via Playwright.

Screenshots are an optional evidence enhancement. Playwright is an optional
dependency (``pip install 'tracelens[screenshots]'`` plus ``playwright
install chromium``); this module lazy-imports it so the core install and the
test suite never require a browser. If Playwright is missing, callers get a
clear :class:`DependencyMissingError` instead of an ``ImportError``.
"""

from __future__ import annotations

from pathlib import Path

from tracelens.errors import DependencyMissingError, EvidenceError
from tracelens.logging import get_logger

_logger = get_logger("screenshots")


def screenshots_available() -> bool:
    """Whether Playwright is importable in the current environment."""
    try:
        import playwright  # noqa: F401
    except ImportError:
        return False
    return True


async def capture_screenshot(
    url: str,
    output_path: str | Path,
    *,
    timeout_ms: int = 15_000,
    user_agent: str | None = None,
    full_page: bool = False,
) -> Path:
    """Render ``url`` in headless Chromium and write a PNG to ``output_path``.

    Returns the written path. Raises :class:`DependencyMissingError` if
    Playwright is not installed, or :class:`EvidenceError` on capture failure.
    """
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:  # pragma: no cover - exercised only without extra
        raise DependencyMissingError("Screenshot capture", "playwright", "screenshots") from exc

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(headless=True)
            try:
                context = await browser.new_context(
                    user_agent=user_agent,
                    viewport={"width": 1280, "height": 800},
                )
                page = await context.new_page()
                await page.goto(url, timeout=timeout_ms, wait_until="domcontentloaded")
                await page.screenshot(path=str(out), full_page=full_page)
            finally:
                await browser.close()
    except DependencyMissingError:
        raise
    except Exception as exc:  # playwright raises a broad family of errors
        raise EvidenceError(f"screenshot capture failed for {url}: {exc}") from exc

    _logger.debug("captured screenshot for %s -> %s", url, out)
    return out
