"""TraceLens command-line interface.

The CLI is the primary product surface (vision Phase 1). It exposes scanning,
source listing, source-health checks, report rendering, scan diffing, the case
workspace, scheduled re-checks, cache management, and the API server — all with
rich, analyst-readable output and ``--json`` everywhere for scripting.
"""

from __future__ import annotations

import asyncio
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from tracelens.ai import verify_scan
from tracelens.catalog import load_catalog
from tracelens.config import Settings, get_settings
from tracelens.logging import configure_logging
from tracelens.models import (
    HealthReport,
    MatchStatus,
    SourceHealth,
    SourceResult,
    UsernameScan,
)
from tracelens.version import __version__

if TYPE_CHECKING:
    from tracelens.cases import CaseStore
    from tracelens.scheduler import RecheckResult, ScheduleStore

app = typer.Typer(
    help="TraceLens — evidence-grade username intelligence.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()
err_console = Console(stderr=True)

_STATUS_STYLE = {
    MatchStatus.found: "bold green",
    MatchStatus.possible: "yellow",
    MatchStatus.rejected: "dim",
    MatchStatus.blocked: "magenta",
    MatchStatus.error: "red",
    MatchStatus.unknown: "dim",
}

_SORT_RANK = {
    MatchStatus.found: 0,
    MatchStatus.possible: 1,
    MatchStatus.blocked: 2,
    MatchStatus.unknown: 3,
    MatchStatus.error: 4,
    MatchStatus.rejected: 5,
}


# --- helpers -------------------------------------------------------------


def _csv(value: str | None) -> list[str] | None:
    if not value:
        return None
    return [item.strip() for item in value.split(",") if item.strip()]


def _expand_variants(value: str) -> list[str]:
    """Expand a Sherlock-style ``{?}`` placeholder into ``_``/``-``/``.`` variants."""
    if "{?}" not in value:
        return [value]
    return [value.replace("{?}", symbol) for symbol in ("_", "-", ".")]


def _suffix_path(path: Path, suffix: str) -> Path:
    """Insert a sanitized ``suffix`` before the extension (for per-username files).

    Strips path separators and collapses ``..`` so a username can never alter the
    target directory, while keeping legitimate ``.``/``-``/``_`` (e.g. the ``{?}``
    variant ``a.b``). ``with_name`` already confines the result to ``path``'s dir.
    """
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", suffix)
    safe = re.sub(r"\.\.+", ".", safe).strip("._-") or "scan"
    return path.with_name(f"{path.stem}-{safe}{path.suffix}")


def _build_settings(**overrides: object) -> Settings:
    base = get_settings()
    return base.model_copy(update={k: v for k, v in overrides.items() if v is not None})


def _sorted_results(scan: UsernameScan) -> list[SourceResult]:
    return sorted(
        scan.results,
        key=lambda r: (_SORT_RANK.get(r.status, 9), -r.confidence, r.source_name.lower()),
    )


def _render_scan(scan: UsernameScan, *, show_confidence: bool) -> None:
    table = Table(title=f"TraceLens results for '{scan.username}'", expand=False)
    table.add_column("Source")
    table.add_column("Category", style="dim")
    table.add_column("Status")
    table.add_column("Conf.", justify="right")
    table.add_column("Profile URL", overflow="fold")

    for r in _sorted_results(scan):
        style = _STATUS_STYLE.get(r.status, "")
        table.add_row(
            r.source_name,
            r.category,
            f"[{style}]{r.status.value}[/{style}]",
            f"{r.confidence:.2f}",
            r.profile_url,
        )
    console.print(table)

    s = scan.summary()
    console.print(
        f"[bold green]Found:[/] {s['found']}   "
        f"[yellow]Possible:[/] {s['possible']}   "
        f"[dim]Rejected:[/] {s['rejected']}   "
        f"[magenta]Blocked:[/] {s['blocked']}   "
        f"[red]Errors:[/] {s['error']}   "
        f"(of {s['total']} sources in {scan.duration_seconds or 0:.2f}s)"
    )

    if show_confidence:
        for r in _sorted_results(scan):
            if not r.signals:
                continue
            console.print(f"\n[bold]{r.source_name}[/] — {r.status.value} ({r.confidence:.2f})")
            for sig in sorted(r.signals, key=lambda x: abs(x.weight), reverse=True):
                color = "green" if sig.weight >= 0 else "red"
                console.print(f"  [{color}]{sig.weight:+.2f}[/] · {sig.reason}")

    if scan.verification is not None:
        _render_verification(scan)


def _render_verification(scan: UsernameScan) -> None:
    v = scan.verification
    if v is None:
        return
    body_parts: list[str] = []
    provider = f"{v.provider}" + (f" ({v.model})" if v.model else "")
    if v.summary:
        body_parts.append(v.summary)
    if v.clusters:
        body_parts.append("\n[bold]Identity clusters:[/]")
        for c in v.clusters:
            body_parts.append(
                f"  • {c.label} [{c.confidence:.2f}] — {', '.join(c.members)}"
            )
    if v.false_positives:
        body_parts.append("\n[bold]Likely false positives:[/]")
        for f in v.false_positives:
            body_parts.append(f"  • {f.source_id} — {f.reason}")
    console.print(
        Panel(
            "\n".join(body_parts) or "No verification findings.",
            title=f"AI verification · {provider}",
            border_style="cyan",
        )
    )


def _fail(message: str) -> None:
    err_console.print(f"[red]error:[/] {message}")
    raise typer.Exit(code=1)


# --- main callback -------------------------------------------------------


@app.callback()
def main(
    verbose: bool = typer.Option(False, "--verbose", "-v", help="Enable debug logging."),
    quiet: bool = typer.Option(False, "--quiet", "-q", help="Only log warnings and errors."),
) -> None:
    """TraceLens command-line interface."""
    configure_logging(logging.DEBUG if verbose else logging.INFO, quiet=quiet)


@app.command()
def version() -> None:
    """Print the TraceLens version."""
    console.print(f"TraceLens {__version__}")


# --- scan ----------------------------------------------------------------


@app.command()
def username(
    value: str = typer.Argument(..., help="Username to investigate. Use {?} for _/-/. variants."),
    json_output: bool = typer.Option(False, "--json", help="Print the scan as JSON."),
    report: Path | None = typer.Option(None, "--report", help="Write an HTML report."),
    json_out: Path | None = typer.Option(None, "--json-out", help="Write the scan JSON."),
    csv_out: Path | None = typer.Option(None, "--csv", help="Write a CSV report."),
    xlsx_out: Path | None = typer.Option(
        None, "--xlsx", help="Write an Excel report (requires the xlsx extra)."
    ),
    sources: str | None = typer.Option(None, "--sources", help="Comma-separated source ids."),
    categories: str | None = typer.Option(None, "--categories", help="Comma-separated categories."),
    min_reliability: float | None = typer.Option(
        None, "--min-reliability", help="Only scan sources at/above this reliability prior."
    ),
    nsfw: bool = typer.Option(False, "--nsfw", help="Include NSFW sources (excluded by default)."),
    no_evidence: bool = typer.Option(False, "--no-evidence", help="Skip page evidence capture."),
    screenshots: bool = typer.Option(
        False, "--screenshots", help="Capture screenshots (requires the screenshots extra)."
    ),
    no_cache: bool = typer.Option(False, "--no-cache", help="Bypass the result cache."),
    verify: bool = typer.Option(False, "--verify", help="Run AI/heuristic verification."),
    no_ai: bool = typer.Option(
        False, "--no-ai", help="With --verify, force the heuristic verifier."
    ),
    confidence: bool = typer.Option(False, "--confidence", help="Show per-signal explanations."),
    catalog: Path | None = typer.Option(
        None, "--catalog", help="Custom catalog JSON to merge (Sherlock format auto-detected)."
    ),
) -> None:
    """Scan sources for a username and score the evidence."""
    settings = _build_settings(
        cache_enabled=False if no_cache else None,
        capture_evidence=False if no_evidence else None,
        capture_screenshots=True if screenshots else None,
    )
    try:
        cat = load_catalog(catalog)
    except Exception as exc:
        _fail(str(exc))

    from tracelens.scanner import scan_username as _scan

    usernames = _expand_variants(value)
    multi = len(usernames) > 1

    async def run_one(name: str) -> UsernameScan:
        completed = {"n": 0}
        specs = cat.select(
            ids=_csv(sources),
            categories=_csv(categories),
            min_reliability=min_reliability,
            include_nsfw=nsfw,
        )
        total = len(specs)
        if total == 0:
            _fail("no sources matched the given filters")
        with console.status(f"Scanning '{name}' 0/{total}…", spinner="dots") as status:

            def progress(_r: SourceResult) -> None:
                completed["n"] += 1
                status.update(f"Scanning '{name}' {completed['n']}/{total}…")

            scan = await _scan(
                name,
                catalog=cat,
                sources=_csv(sources),
                categories=_csv(categories),
                min_reliability=min_reliability,
                include_nsfw=nsfw,
                settings=settings,
                progress=progress,
            )
            if verify:
                status.update("Verifying evidence…")
                scan.verification = await verify_scan(
                    scan, settings=settings, prefer_ai=not no_ai
                )
        return scan

    async def run_all() -> list[UsernameScan]:
        return [await run_one(name) for name in usernames]

    scans = asyncio.run(run_all())

    for scan in scans:
        if json_out:
            from tracelens.report import write_json_report

            path = _suffix_path(json_out, scan.username) if multi else json_out
            write_json_report(scan, path)
            console.print(f"Wrote scan JSON: {path}")
        if report:
            from tracelens.report import write_html_report

            path = _suffix_path(report, scan.username) if multi else report
            write_html_report(scan, path)
            console.print(f"Wrote HTML report: {path}")
        if csv_out:
            from tracelens.report import write_csv_report

            path = _suffix_path(csv_out, scan.username) if multi else csv_out
            write_csv_report(scan, path)
            console.print(f"Wrote CSV report: {path}")
        if xlsx_out:
            from tracelens.errors import DependencyMissingError
            from tracelens.report import write_xlsx_report

            try:
                path = _suffix_path(xlsx_out, scan.username) if multi else xlsx_out
                write_xlsx_report(scan, path)
                console.print(f"Wrote XLSX report: {path}")
            except DependencyMissingError as exc:
                _fail(str(exc))

        if json_output:
            from tracelens.report import scan_to_json

            console.print_json(scan_to_json(scan))
        else:
            _render_scan(scan, show_confidence=confidence)


# --- sources -------------------------------------------------------------


@app.command()
def sources(
    category: str | None = typer.Option(None, "--category", help="Filter by category."),
    json_output: bool = typer.Option(False, "--json", help="Print as JSON."),
    catalog: Path | None = typer.Option(None, "--catalog", help="Custom catalog JSON to merge."),
) -> None:
    """List the sources in the catalog."""
    cat = load_catalog(catalog)
    specs = cat.select(categories=_csv(category))
    if json_output:
        import json

        console.print_json(
            json.dumps([s.model_dump(mode="json") for s in specs])
        )
        return
    table = Table(title=f"TraceLens catalog v{cat.version} ({len(specs)} sources)")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("Category", style="dim")
    table.add_column("Detection", style="dim")
    table.add_column("Reliability", justify="right")
    for s in sorted(specs, key=lambda x: (x.category, x.id)):
        table.add_row(s.id, s.name, s.category, s.detection.value, f"{s.reliability:.2f}")
    console.print(table)


@app.command(name="import-sherlock")
def import_sherlock(
    data_file: Path = typer.Argument(..., help="Path to a Sherlock data.json file."),
    out: Path = typer.Option(..., "--out", "-o", help="Write the converted catalog JSON here."),
    reliability: float = typer.Option(
        0.75, "--reliability", help="Default reliability prior for imported (unvetted) sources."
    ),
) -> None:
    """Convert a Sherlock data.json into a TraceLens catalog.

    The result can be used directly with --catalog, giving TraceLens's engine
    (confidence, evidence, challenge detection, verification) Sherlock's breadth.
    """
    from tracelens.sherlock_import import load_sherlock_file

    try:
        cat = load_sherlock_file(data_file, default_reliability=reliability)
    except Exception as exc:
        _fail(str(exc))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(cat.model_dump_json(indent=2, exclude_defaults=True), encoding="utf-8")
    console.print(f"Imported {len(cat)} sources -> {out}")


# --- health --------------------------------------------------------------


@app.command()
def health(
    sources: str | None = typer.Option(None, "--sources", help="Comma-separated source ids."),
    category: str | None = typer.Option(None, "--category", help="Filter by category."),
    json_output: bool = typer.Option(False, "--json", help="Print as JSON."),
) -> None:
    """Probe sources with known handles to verify their detection still works."""
    from tracelens.health import run_health_checks

    settings = get_settings()

    async def run() -> HealthReport:
        total_holder = {"done": 0}
        with console.status("Running health checks…", spinner="dots") as status:

            def progress(_h: SourceHealth) -> None:
                total_holder["done"] += 1
                status.update(f"Probed {total_holder['done']} sources…")

            return await run_health_checks(
                sources=_csv(sources),
                categories=_csv(category),
                settings=settings,
                progress=progress,
            )

    report = asyncio.run(run())
    if json_output:
        console.print_json(report.model_dump_json())
        return
    table = Table(
        title=f"Source health ({report.healthy_count} healthy / "
        f"{report.unhealthy_count} unhealthy)"
    )
    table.add_column("Source")
    table.add_column("Health")
    table.add_column("Detail", overflow="fold")
    table.add_column("Latency", justify="right")
    for h in sorted(report.results, key=lambda x: (x.healthy, x.source_id)):
        mark = "[green]healthy[/]" if h.healthy else "[red]unhealthy[/]"
        latency = f"{h.latency_ms} ms" if h.latency_ms is not None else "—"
        table.add_row(h.source_name, mark, h.detail, latency)
    console.print(table)


# --- report / diff -------------------------------------------------------


@app.command()
def report(
    scan_json: Path = typer.Argument(..., help="A scan JSON file produced by --json-out."),
    out: Path = typer.Option(..., "--report", "-o", help="HTML output path."),
) -> None:
    """Render an HTML report from a saved scan JSON file."""
    from tracelens.report import load_scan, write_html_report

    try:
        scan = load_scan(scan_json)
    except Exception as exc:
        _fail(f"could not load scan: {exc}")
    write_html_report(scan, out)
    console.print(f"Wrote HTML report: {out}")


@app.command()
def diff(
    old: Path = typer.Argument(..., help="Older scan JSON."),
    new: Path = typer.Argument(..., help="Newer scan JSON."),
    json_output: bool = typer.Option(False, "--json", help="Print as JSON."),
) -> None:
    """Show what changed between two scans of the same username."""
    from tracelens.diff import diff_scans
    from tracelens.report import load_scan

    try:
        old_scan = load_scan(old)
        new_scan = load_scan(new)
    except Exception as exc:
        _fail(f"could not load scans: {exc}")
    d = diff_scans(old_scan, new_scan)
    if json_output:
        console.print_json(d.model_dump_json())
        return
    if not d.has_changes:
        console.print(f"[green]No changes[/] for '{d.username}' between the two scans.")
        return
    table = Table(title=f"Changes for '{d.username}' ({len(d.changes)})")
    table.add_column("Source")
    table.add_column("Change")
    table.add_column("Detail", overflow="fold")
    for c in d.changes:
        table.add_row(c.source_name, c.change.value, c.detail)
    console.print(table)


# --- cache ---------------------------------------------------------------

cache_app = typer.Typer(help="Manage the result cache.", no_args_is_help=True)
app.add_typer(cache_app, name="cache")


@cache_app.command("clear")
def cache_clear() -> None:
    """Delete all cached results."""
    from tracelens.cache import ResultCache

    settings = get_settings()
    cache = ResultCache(settings.cache_dir, ttl_seconds=settings.cache_ttl_seconds)
    removed = cache.clear()
    console.print(f"Cleared {removed} cached result(s) from {settings.cache_dir}")


@cache_app.command("info")
def cache_info() -> None:
    """Show cache location and entry count."""
    settings = get_settings()
    results_dir = settings.cache_dir / "results"
    count = len(list(results_dir.glob("*.json"))) if results_dir.exists() else 0
    console.print(f"Cache dir: {settings.cache_dir}")
    console.print(f"Entries:   {count}")
    console.print(f"TTL:       {settings.cache_ttl_seconds}s")


# --- cases ---------------------------------------------------------------

case_app = typer.Typer(help="Manage investigation cases.", no_args_is_help=True)
app.add_typer(case_app, name="case")


def _case_store() -> CaseStore:
    from tracelens.cases import CaseStore

    settings = get_settings()
    return CaseStore(settings.cases_db_path)


@case_app.command("create")
def case_create(
    name: str = typer.Argument(..., help="Case name."),
    description: str = typer.Option("", "--description", "-d"),
    tags: str | None = typer.Option(None, "--tags", help="Comma-separated tags."),
) -> None:
    """Create a new case."""
    store = _case_store()
    case = store.create_case(name, description=description, tags=_csv(tags) or [])
    console.print(f"Created case [bold]{case.id}[/] — {case.name}")


@case_app.command("list")
def case_list() -> None:
    """List cases."""
    store = _case_store()
    cases = store.list_cases()
    if not cases:
        console.print("No cases yet.")
        return
    table = Table(title=f"Cases ({len(cases)})")
    table.add_column("ID")
    table.add_column("Name")
    table.add_column("Status")
    table.add_column("Subjects")
    table.add_column("Scans", justify="right")
    for c in cases:
        table.add_row(
            c.id[:12], c.name, c.status.value, ", ".join(c.subjects), str(len(c.scan_ids))
        )
    console.print(table)


@case_app.command("show")
def case_show(case_id: str = typer.Argument(...)) -> None:
    """Show a case and its scans."""
    from tracelens.errors import CaseNotFoundError

    store = _case_store()
    try:
        case = store.get_case(case_id)
    except CaseNotFoundError as exc:
        _fail(str(exc))
    console.print(Panel(
        f"[bold]{case.name}[/] ({case.status.value})\n"
        f"{case.description}\n\n"
        f"Subjects: {', '.join(case.subjects) or '—'}\n"
        f"Tags: {', '.join(case.tags) or '—'}\n"
        f"Scans: {len(case.scan_ids)}\n"
        f"Notes: {case.notes or '—'}",
        title=f"Case {case.id}",
    ))


@case_app.command("scan")
def case_scan(
    case_id: str = typer.Argument(...),
    value: str = typer.Argument(..., help="Username to scan."),
    verify: bool = typer.Option(False, "--verify"),
) -> None:
    """Run a scan and attach it to a case."""
    from tracelens.errors import CaseNotFoundError
    from tracelens.scanner import scan_username as _scan

    store = _case_store()
    settings = get_settings()
    try:
        store.get_case(case_id)
    except CaseNotFoundError as exc:
        _fail(str(exc))

    async def run() -> UsernameScan:
        with console.status(f"Scanning '{value}'…", spinner="dots"):
            scan = await _scan(value, settings=settings)
            if verify:
                scan.verification = await verify_scan(scan, settings=settings)
        return scan

    scan = asyncio.run(run())
    store.add_scan(scan, case_id=case_id)
    console.print(f"Attached scan [bold]{scan.scan_id[:12]}[/] to case {case_id[:12]}")
    _render_scan(scan, show_confidence=False)


@case_app.command("delete")
def case_delete(case_id: str = typer.Argument(...)) -> None:
    """Delete a case and its scans."""
    from tracelens.errors import CaseNotFoundError

    store = _case_store()
    try:
        store.delete_case(case_id)
    except CaseNotFoundError as exc:
        _fail(str(exc))
    console.print(f"Deleted case {case_id}")


# --- schedules -----------------------------------------------------------

schedule_app = typer.Typer(help="Manage scheduled re-checks.", no_args_is_help=True)
app.add_typer(schedule_app, name="schedule")


def _schedule_store() -> ScheduleStore:
    from tracelens.scheduler import ScheduleStore

    settings = get_settings()
    return ScheduleStore(settings.data_dir / "schedules.db")


@schedule_app.command("add")
def schedule_add(
    value: str = typer.Argument(..., help="Username to monitor."),
    interval: int = typer.Option(..., "--interval", help="Seconds between re-checks (min 60)."),
    sources: str | None = typer.Option(None, "--sources"),
    case_id: str | None = typer.Option(None, "--case"),
    label: str = typer.Option("", "--label"),
) -> None:
    """Add a monitoring schedule."""
    if interval < 60:
        _fail("interval must be at least 60 seconds")
    store = _schedule_store()
    schedule = store.create(
        value, interval, sources=_csv(sources), case_id=case_id, label=label
    )
    console.print(f"Created schedule [bold]{schedule.id[:12]}[/] for '{value}' every {interval}s")


@schedule_app.command("list")
def schedule_list() -> None:
    """List monitoring schedules."""
    store = _schedule_store()
    schedules = store.list_schedules()
    if not schedules:
        console.print("No schedules.")
        return
    table = Table(title=f"Schedules ({len(schedules)})")
    table.add_column("ID")
    table.add_column("Username")
    table.add_column("Every")
    table.add_column("Next run")
    table.add_column("Active")
    for s in schedules:
        table.add_row(
            s.id[:12],
            s.username,
            f"{s.interval_seconds}s",
            s.next_run_at.strftime("%Y-%m-%d %H:%M"),
            "yes" if s.active else "no",
        )
    console.print(table)


@schedule_app.command("remove")
def schedule_remove(schedule_id: str = typer.Argument(...)) -> None:
    """Remove a schedule."""
    store = _schedule_store()
    store.delete(schedule_id)
    console.print(f"Removed schedule {schedule_id}")


@schedule_app.command("run-due")
def schedule_run_due() -> None:
    """Run all schedules that are currently due."""
    from tracelens.audit import AuditLog
    from tracelens.cases import CaseStore
    from tracelens.scheduler import run_due_schedules

    settings = get_settings()
    store = _schedule_store()
    case_store = CaseStore(settings.cases_db_path)
    audit = AuditLog(settings.audit_log_path)

    async def run() -> list[RecheckResult]:
        with console.status("Running due schedules…", spinner="dots"):
            return await run_due_schedules(
                store, case_store=case_store, audit=audit, settings=settings
            )

    results = asyncio.run(run())
    if not results:
        console.print("No schedules were due.")
        return
    for r in results:
        changes = len(r.diff.changes) if r.diff else 0
        console.print(f"• {r.username}: scan {r.scan_id[:12]} ({changes} change(s))")


# --- serve ---------------------------------------------------------------


@app.command()
def serve(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8000, "--port"),
) -> None:
    """Run the TraceLens API server."""
    try:
        import uvicorn
    except ImportError:
        _fail("the API server requires: pip install 'tracelens[api]'")

    from tracelens.api import create_app

    settings = get_settings()
    settings.ensure_dirs()
    app_instance = create_app(settings)
    if not settings.api_keys:
        err_console.print(
            "[yellow]warning:[/] API is running without authentication "
            "(set TRACELENS_API_KEYS to require keys)."
        )
    uvicorn.run(app_instance, host=host, port=port)


if __name__ == "__main__":  # pragma: no cover
    app()
