from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
import respx

from tracelens.errors import DependencyMissingError
from tracelens.scanner import scan_username
from tracelens.scheduler import ScheduleStore, run_scheduler_loop


@respx.mock
async def test_scan_captures_screenshot(sample_catalog, settings, monkeypatch, tmp_path) -> None:
    async def fake_capture(url, out, **kwargs):
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(b"\x89PNG")
        return Path(out)

    monkeypatch.setattr("tracelens.screenshots.capture_screenshot", fake_capture)
    respx.get("https://github.test/u").mock(
        return_value=httpx.Response(200, text="<title>u</title>")
    )
    s = settings.model_copy(update={"data_dir": tmp_path / "d"})
    scan = await scan_username(
        "u",
        catalog=sample_catalog,
        settings=s,
        sources=["github"],
        capture_screenshots=True,
    )
    assert scan.results[0].evidence is not None
    assert scan.results[0].evidence.screenshot_path is not None


@respx.mock
async def test_screenshot_dependency_missing_disables(
    sample_catalog, settings, monkeypatch
) -> None:
    async def fake_capture(url, out, **kwargs):
        raise DependencyMissingError("Screenshot capture", "playwright", "screenshots")

    monkeypatch.setattr("tracelens.screenshots.capture_screenshot", fake_capture)
    respx.get("https://github.test/u").mock(
        return_value=httpx.Response(200, text="<title>u</title>")
    )
    scan = await scan_username(
        "u",
        catalog=sample_catalog,
        settings=settings,
        sources=["github"],
        capture_screenshots=True,
    )
    assert scan.results[0].evidence.screenshot_path is None  # gracefully skipped


async def test_scheduler_loop_runs_then_stops(tmp_path, settings, monkeypatch) -> None:
    store = ScheduleStore(tmp_path / "s.db")
    stop = asyncio.Event()
    calls = {"n": 0}

    async def fake_run_due(*args, **kwargs):
        calls["n"] += 1
        stop.set()
        return []

    monkeypatch.setattr("tracelens.scheduler.run_due_schedules", fake_run_due)
    await run_scheduler_loop(store, settings=settings, poll_interval=0.01, stop_event=stop)
    assert calls["n"] >= 1
