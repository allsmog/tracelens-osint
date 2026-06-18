from __future__ import annotations

import httpx
import respx

from tracelens.cache import ResultCache
from tracelens.models import MatchStatus
from tracelens.scanner import HostRateLimiter, scan_username


@respx.mock
async def test_basic_scan(sample_catalog, settings) -> None:
    respx.get("https://github.test/alice").mock(
        return_value=httpx.Response(200, text="<title>alice</title>")
    )
    respx.get("https://reddit.test/user/alice").mock(
        return_value=httpx.Response(200, text="Sorry, nobody goes by that name")
    )
    respx.route().mock(return_value=httpx.Response(404))

    scan = await scan_username(
        "alice", catalog=sample_catalog, settings=settings, sources=["github", "reddit"]
    )
    by_id = {r.source_id: r for r in scan.results}
    assert by_id["github"].status == MatchStatus.found
    assert by_id["reddit"].status == MatchStatus.rejected
    assert scan.catalog_version == "test-1.0"
    assert scan.duration_seconds is not None
    assert scan.options is not None and scan.options.sources == ["github", "reddit"]


@respx.mock
async def test_progress_callback_called(sample_catalog, settings) -> None:
    respx.route().mock(return_value=httpx.Response(404))
    seen = []
    await scan_username(
        "u",
        catalog=sample_catalog,
        settings=settings,
        sources=["github", "reddit", "vk"],
        progress=seen.append,
    )
    assert len(seen) == 3


@respx.mock
async def test_cache_hit_avoids_second_request(sample_catalog, settings, tmp_path) -> None:
    route = respx.get("https://github.test/u").mock(
        return_value=httpx.Response(200, text="<title>u</title>")
    )
    cache = ResultCache(tmp_path / "c", enabled=True, ttl_seconds=1000)
    await scan_username(
        "u", catalog=sample_catalog, settings=settings, sources=["github"], cache=cache
    )
    assert route.call_count == 1
    scan2 = await scan_username(
        "u", catalog=sample_catalog, settings=settings, sources=["github"], cache=cache
    )
    assert route.call_count == 1  # served from cache
    assert scan2.results[0].from_cache is True


@respx.mock
async def test_retry_on_transient_error(sample_catalog, settings) -> None:
    retry_settings = settings.model_copy(update={"max_retries": 1, "retry_backoff_seconds": 0.0})
    respx.get("https://github.test/u").mock(
        side_effect=[httpx.ConnectError("boom"), httpx.Response(200, text="<title>u</title>")]
    )
    scan = await scan_username(
        "u", catalog=sample_catalog, settings=retry_settings, sources=["github"]
    )
    assert scan.results[0].status == MatchStatus.found


@respx.mock
async def test_min_reliability_filter(sample_catalog, settings) -> None:
    respx.route().mock(return_value=httpx.Response(404))
    scan = await scan_username(
        "u", catalog=sample_catalog, settings=settings, min_reliability=0.9
    )
    assert "weak" not in {r.source_id for r in scan.results}


async def test_host_rate_limiter_no_op_at_zero() -> None:
    limiter = HostRateLimiter(0)
    await limiter.acquire("example.com")  # returns immediately, no error
