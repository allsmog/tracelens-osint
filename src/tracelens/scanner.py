"""Scan orchestration.

:func:`scan_username` fans a username out across the selected catalog sources
with bounded concurrency, per-host rate limiting, transient-error retries,
result caching, and optional screenshot capture, returning a single
:class:`UsernameScan`. It is the main programmatic entry point for the library.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from tracelens.cache import ResultCache
from tracelens.catalog import Catalog, load_catalog
from tracelens.config import Settings, get_settings
from tracelens.logging import get_logger
from tracelens.models import MatchStatus, ScanOptions, SourceResult, UsernameScan
from tracelens.sources import SourceAdapter, adapters_from_specs

_logger = get_logger("scanner")

#: Result statuses worth caching (deterministic-ish; transient states are not).
_CACHEABLE = frozenset({MatchStatus.found, MatchStatus.possible, MatchStatus.rejected})

ProgressCallback = Callable[[SourceResult], None]


class HostRateLimiter:
    """Token-free per-host throttle enforcing a minimum inter-request interval."""

    def __init__(self, rate_per_second: float) -> None:
        self.min_interval = 1.0 / rate_per_second if rate_per_second > 0 else 0.0
        self._next_at: dict[str, float] = {}
        self._lock = asyncio.Lock()

    async def acquire(self, host: str) -> None:
        if self.min_interval <= 0:
            return
        loop = asyncio.get_running_loop()
        async with self._lock:
            now = loop.time()
            scheduled = self._next_at.get(host, now)
            wait = max(0.0, scheduled - now)
            self._next_at[host] = max(now, scheduled) + self.min_interval
        if wait:
            await asyncio.sleep(wait)


def build_client(settings: Settings) -> httpx.AsyncClient:
    """Construct the shared :class:`httpx.AsyncClient` for a scan."""
    timeout = httpx.Timeout(
        settings.timeout_seconds,
        connect=settings.connect_timeout_seconds,
    )
    headers = {
        "User-Agent": settings.user_agent,
        "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    return httpx.AsyncClient(
        follow_redirects=settings.follow_redirects,
        timeout=timeout,
        headers=headers,
        verify=settings.verify_ssl,
        proxy=settings.proxy,
        limits=httpx.Limits(max_connections=settings.concurrency * 2),
    )


async def _check_with_retry(
    adapter: SourceAdapter,
    client: httpx.AsyncClient,
    username: str,
    *,
    settings: Settings,
    rate_limiter: HostRateLimiter,
    capture_evidence: bool,
) -> SourceResult:
    host = urlsplit(adapter.spec.request_url(username)).netloc
    attempts = settings.max_retries + 1
    result: SourceResult | None = None
    for attempt in range(attempts):
        await rate_limiter.acquire(host)
        result = await adapter.check(client, username, capture_evidence=capture_evidence)
        if result.status != MatchStatus.error or attempt == attempts - 1:
            return result
        await asyncio.sleep(settings.retry_backoff_seconds * (2**attempt))
    assert result is not None
    return result


async def _maybe_screenshot(
    result: SourceResult,
    *,
    settings: Settings,
    scan_id: str,
    semaphore: asyncio.Semaphore,
    state: dict[str, bool],
) -> None:
    """Capture a screenshot for a matched result, if enabled and available."""
    if not result.is_match or not state["enabled"] or result.evidence is None:
        return
    from tracelens.errors import DependencyMissingError, EvidenceError
    from tracelens.screenshots import capture_screenshot

    target = result.evidence.final_url or result.profile_url
    out = settings.evidence_dir / scan_id / f"{result.source_id}.png"
    async with semaphore:
        try:
            path = await capture_screenshot(
                target, out, user_agent=settings.user_agent
            )
            result.evidence.screenshot_path = str(path)
        except DependencyMissingError as exc:
            state["enabled"] = False
            _logger.warning("Screenshots disabled: %s", exc)
        except EvidenceError as exc:
            _logger.debug("screenshot failed for %s: %s", result.source_id, exc)


async def scan_username(
    username: str,
    *,
    catalog: Catalog | None = None,
    sources: list[str] | None = None,
    categories: list[str] | None = None,
    tags: list[str] | None = None,
    min_reliability: float | None = None,
    include_nsfw: bool = False,
    settings: Settings | None = None,
    cache: ResultCache | None = None,
    capture_evidence: bool | None = None,
    capture_screenshots: bool | None = None,
    progress: ProgressCallback | None = None,
) -> UsernameScan:
    """Scan ``username`` across the selected sources and return a scored scan.

    All selection filters are optional; with none set, the whole catalog runs.
    Network, evidence, caching, and concurrency behaviour come from ``settings``.
    """
    settings = settings or get_settings()
    catalog = catalog or load_catalog()
    capture_evidence = settings.capture_evidence if capture_evidence is None else capture_evidence
    capture_screenshots = (
        settings.capture_screenshots if capture_screenshots is None else capture_screenshots
    )

    specs = catalog.select(
        ids=sources,
        categories=categories,
        tags=tags,
        min_reliability=min_reliability,
        include_nsfw=include_nsfw,
    )
    adapters = adapters_from_specs(specs)

    if cache is None:
        cache = ResultCache(
            settings.cache_dir,
            ttl_seconds=settings.cache_ttl_seconds,
            enabled=settings.cache_enabled,
        )

    scan = UsernameScan(
        username=username,
        results=[],
        catalog_version=catalog.version,
        options=ScanOptions(
            sources=sources,
            categories=categories,
            timeout_seconds=settings.timeout_seconds,
            concurrency=settings.concurrency,
            capture_evidence=capture_evidence,
            capture_screenshots=capture_screenshots,
            cache_enabled=cache.enabled,
        ),
    )

    rate_limiter = HostRateLimiter(settings.rate_limit_per_host)
    semaphore = asyncio.Semaphore(settings.concurrency)
    shot_semaphore = asyncio.Semaphore(2)
    shot_state = {"enabled": capture_screenshots}

    start = time.perf_counter()

    async with build_client(settings) as client:

        async def run(adapter: SourceAdapter) -> SourceResult:
            cached = cache.get(adapter.id, username)
            if cached is not None:
                if progress is not None:
                    progress(cached)
                return cached
            async with semaphore:
                result = await _check_with_retry(
                    adapter,
                    client,
                    username,
                    settings=settings,
                    rate_limiter=rate_limiter,
                    capture_evidence=capture_evidence,
                )
            if result.status in _CACHEABLE:
                cache.set(adapter.id, username, result)
            await _maybe_screenshot(
                result,
                settings=settings,
                scan_id=scan.scan_id,
                semaphore=shot_semaphore,
                state=shot_state,
            )
            if progress is not None:
                progress(result)
            return result

        results = await asyncio.gather(*(run(adapter) for adapter in adapters))

    scan.results = list(results)
    scan.duration_seconds = round(time.perf_counter() - start, 3)
    return scan
