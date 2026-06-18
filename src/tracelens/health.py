"""Source health checks.

A source is *healthy* when its detection logic still distinguishes a real
profile from a missing one. We verify that by probing each source with a known
existing handle and a synthetic non-existent handle and confirming the results
land on the expected sides of the line. Health checks are how TraceLens stays
honest about which sources are currently reliable, broken, or blocking.
"""

from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable
from urllib.parse import urlsplit

import httpx

from tracelens.catalog import Catalog, SourceSpec, load_catalog
from tracelens.config import Settings, get_settings
from tracelens.logging import get_logger
from tracelens.models import HealthReport, MatchStatus, SourceHealth
from tracelens.scanner import HostRateLimiter, build_client
from tracelens.sources import SourceAdapter

_logger = get_logger("health")


def absent_handle(spec: SourceSpec) -> str:
    """Return a handle that should not exist, honouring the source's format.

    Deterministic per source so health runs are reproducible. The generated
    handle is alphanumeric and starts with a letter, which satisfies every
    username constraint in the bundled catalog; if a source explicitly provides
    ``known_absent`` we use that instead.
    """
    if spec.known_absent:
        return spec.known_absent
    suffix = hashlib.sha1(spec.id.encode()).hexdigest()[:8]
    return f"tracelensabsent{suffix}"


async def check_source_health(
    adapter: SourceAdapter,
    client: httpx.AsyncClient,
    *,
    rate_limiter: HostRateLimiter,
) -> SourceHealth:
    """Probe one source with present and absent handles."""
    spec = adapter.spec
    present_status: MatchStatus | None = None
    absent_status: MatchStatus | None = None
    latency_ms: int | None = None
    error: str | None = None

    try:
        if spec.known_present:
            await rate_limiter.acquire(urlsplit(spec.request_url(spec.known_present)).netloc)
            present = await adapter.check(client, spec.known_present, capture_evidence=False)
            present_status = present.status
            latency_ms = present.elapsed_ms

        absent_user = absent_handle(spec)
        await rate_limiter.acquire(urlsplit(spec.request_url(absent_user)).netloc)
        absent = await adapter.check(client, absent_user, capture_evidence=False)
        absent_status = absent.status
    except Exception as exc:  # defensive: a health probe must never crash a run
        error = str(exc)

    present_detected = present_status.is_match if present_status is not None else None
    absent_detected = (
        absent_status == MatchStatus.rejected if absent_status is not None else None
    )

    # Healthy: the known profile is detected as a match AND the synthetic handle
    # is correctly rejected. A blocked probe is explicitly unhealthy.
    if error is not None:
        healthy = False
        detail = f"probe error: {error}"
    elif present_status == MatchStatus.blocked or absent_status == MatchStatus.blocked:
        healthy = False
        detail = "source is blocking automated requests"
    elif present_detected is None:
        healthy = bool(absent_detected)
        detail = f"no known-present handle; absent probe -> {absent_status}"
    else:
        healthy = bool(present_detected) and bool(absent_detected)
        present_label = present_status.value if present_status else "n/a"
        absent_label = absent_status.value if absent_status else "n/a"
        detail = (
            f"present({spec.known_present}) -> {present_label}; absent -> {absent_label}"
        )

    return SourceHealth(
        source_id=spec.id,
        source_name=spec.name,
        healthy=healthy,
        present_detected=present_detected,
        absent_detected=absent_detected,
        present_probe_status=present_status,
        absent_probe_status=absent_status,
        latency_ms=latency_ms,
        detail=detail,
        error=error,
    )


async def run_health_checks(
    *,
    catalog: Catalog | None = None,
    sources: list[str] | None = None,
    categories: list[str] | None = None,
    settings: Settings | None = None,
    progress: Callable[[SourceHealth], None] | None = None,
) -> HealthReport:
    """Probe the selected sources and return an aggregated :class:`HealthReport`."""
    settings = settings or get_settings()
    catalog = catalog or load_catalog()
    specs = catalog.select(ids=sources, categories=categories)
    adapters = [SourceAdapter(spec) for spec in specs]

    rate_limiter = HostRateLimiter(settings.rate_limit_per_host)
    semaphore = asyncio.Semaphore(settings.concurrency)

    async with build_client(settings) as client:

        async def run_one(adapter: SourceAdapter) -> SourceHealth:
            async with semaphore:
                health = await check_source_health(adapter, client, rate_limiter=rate_limiter)
            if progress is not None:
                progress(health)
            return health

        results = await asyncio.gather(*(run_one(adapter) for adapter in adapters))

    return HealthReport(catalog_version=catalog.version, results=list(results))
