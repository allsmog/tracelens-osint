from __future__ import annotations

import httpx
import respx

from tracelens.health import absent_handle, run_health_checks


@respx.mock
async def test_healthy_source(sample_catalog, settings) -> None:
    respx.get("https://github.test/present").mock(return_value=httpx.Response(200, text="ok"))
    respx.route().mock(return_value=httpx.Response(404))  # absent handle -> 404
    report = await run_health_checks(
        catalog=sample_catalog, sources=["github"], settings=settings
    )
    assert report.results[0].healthy is True
    assert report.results[0].present_detected is True
    assert report.results[0].absent_detected is True


@respx.mock
async def test_unhealthy_when_present_not_detected(sample_catalog, settings) -> None:
    # reddit's "present" handle returns the not-found marker -> not detected
    respx.get("https://reddit.test/user/present").mock(
        return_value=httpx.Response(200, text="Sorry, nobody goes by that name")
    )
    respx.route().mock(
        return_value=httpx.Response(200, text="Sorry, nobody goes by that name")
    )
    report = await run_health_checks(
        catalog=sample_catalog, sources=["reddit"], settings=settings
    )
    assert report.results[0].healthy is False


@respx.mock
async def test_blocked_source_is_unhealthy(sample_catalog, settings) -> None:
    respx.route().mock(return_value=httpx.Response(403))
    report = await run_health_checks(
        catalog=sample_catalog, sources=["github"], settings=settings
    )
    assert report.results[0].healthy is False
    assert "blocking" in report.results[0].detail


def test_absent_handle_is_alphanumeric_and_deterministic(sample_catalog) -> None:
    spec = sample_catalog.get("github")
    h1 = absent_handle(spec)
    h2 = absent_handle(spec)
    assert h1 == h2
    assert h1.isalnum()
