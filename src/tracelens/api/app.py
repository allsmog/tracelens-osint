"""TraceLens HTTP API (hosted workflow, Milestone 4).

A FastAPI service exposing scanning, source health, the case workspace, scheduled
re-checks, and the audit log. Authentication and per-key rate limiting are
applied to every data endpoint. FastAPI is an optional dependency
(``pip install 'tracelens[api]'``); :func:`create_app` is the entry point.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, HTTPException, Query, Request

from tracelens.ai import verify_scan
from tracelens.api.auth import RateLimiter, authenticate
from tracelens.api.schemas import (
    CaseCreateRequest,
    CaseUpdateRequest,
    CatalogResponse,
    HealthCheckRequest,
    ScanRequest,
    ScheduleCreateRequest,
    SourceInfo,
)
from tracelens.audit import AuditLog
from tracelens.cases import CaseStore
from tracelens.catalog import load_catalog
from tracelens.config import Settings, get_settings
from tracelens.errors import CaseNotFoundError, ScanNotFoundError
from tracelens.health import run_health_checks
from tracelens.logging import get_logger
from tracelens.models import (
    AuditEvent,
    Case,
    HealthReport,
    UsernameScan,
    VerificationReport,
)
from tracelens.scanner import scan_username
from tracelens.scheduler import RecheckResult, Schedule, ScheduleStore, run_due_schedules
from tracelens.version import __version__

_logger = get_logger("api")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = settings or get_settings()
    settings.ensure_dirs()
    catalog = load_catalog()

    app = FastAPI(
        title="TraceLens API",
        version=__version__,
        description="Evidence-grade username intelligence.",
    )
    app.state.settings = settings
    app.state.catalog = catalog
    app.state.case_store = CaseStore(settings.cases_db_path)
    app.state.schedule_store = ScheduleStore(settings.data_dir / "schedules.db")
    app.state.audit = AuditLog(settings.audit_log_path)
    app.state.rate_limiter = RateLimiter(settings.api_rate_limit_per_minute)

    if not settings.api_keys:
        _logger.warning(
            "TraceLens API is running WITHOUT authentication (no TRACELENS_API_KEYS set). "
            "Configure API keys before exposing this service."
        )

    def deps(request: Request) -> tuple[Settings, CaseStore, ScheduleStore, AuditLog]:
        return (
            request.app.state.settings,
            request.app.state.case_store,
            request.app.state.schedule_store,
            request.app.state.audit,
        )

    # --- meta -----------------------------------------------------------

    @app.get("/health", tags=["meta"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__, "catalog_version": catalog.version}

    @app.get("/v1/sources", response_model=CatalogResponse, tags=["catalog"])
    async def list_sources(_actor: str = Depends(authenticate)) -> CatalogResponse:
        return CatalogResponse(
            version=catalog.version,
            count=len(catalog),
            sources=[
                SourceInfo(
                    id=s.id,
                    name=s.name,
                    category=s.category,
                    detection=s.detection.value,
                    reliability=s.reliability,
                    tags=list(s.tags),
                )
                for s in catalog.sources
            ],
        )

    # --- scanning -------------------------------------------------------

    @app.post("/v1/scan", response_model=UsernameScan, tags=["scan"])
    async def scan(
        req: ScanRequest,
        request: Request,
        actor: str = Depends(authenticate),
    ) -> UsernameScan:
        settings_, case_store, _schedules, audit = deps(request)
        result = await scan_username(
            req.username,
            catalog=catalog,
            sources=req.sources,
            categories=req.categories,
            min_reliability=req.min_reliability,
            settings=settings_,
            capture_evidence=req.capture_evidence,
        )
        if req.verify:
            result.verification = await verify_scan(
                result, settings=settings_, prefer_ai=req.prefer_ai
            )
        case_store.add_scan(result)
        audit.record(
            "scan",
            actor=actor,
            target=req.username,
            details={"scan_id": result.scan_id, "summary": result.summary()},
        )
        return result

    @app.get("/v1/scans/{scan_id}", response_model=UsernameScan, tags=["scan"])
    async def get_scan(
        scan_id: str, request: Request, _actor: str = Depends(authenticate)
    ) -> UsernameScan:
        _s, case_store, _sched, _audit = deps(request)
        try:
            return case_store.get_scan(scan_id)
        except ScanNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/v1/scans/{scan_id}/verify", response_model=VerificationReport, tags=["scan"])
    async def verify_existing(
        scan_id: str, request: Request, actor: str = Depends(authenticate)
    ) -> VerificationReport:
        settings_, case_store, _sched, audit = deps(request)
        try:
            stored = case_store.get_scan(scan_id)
        except ScanNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        report = await verify_scan(stored, settings=settings_)
        stored.verification = report
        case_store.add_scan(stored)
        audit.record("verify", actor=actor, target=scan_id)
        return report

    @app.post("/v1/health-check", response_model=HealthReport, tags=["catalog"])
    async def health_check(
        req: HealthCheckRequest,
        request: Request,
        _actor: str = Depends(authenticate),
    ) -> HealthReport:
        settings_, *_ = deps(request)
        return await run_health_checks(
            catalog=catalog,
            sources=req.sources,
            categories=req.categories,
            settings=settings_,
        )

    # --- cases ----------------------------------------------------------

    @app.post("/v1/cases", response_model=Case, status_code=201, tags=["cases"])
    async def create_case(
        req: CaseCreateRequest, request: Request, actor: str = Depends(authenticate)
    ) -> Case:
        _s, case_store, _sched, audit = deps(request)
        case = case_store.create_case(
            req.name, description=req.description, subjects=req.subjects, tags=req.tags
        )
        audit.record("case_create", actor=actor, target=case.id, details={"name": case.name})
        return case

    @app.get("/v1/cases", response_model=list[Case], tags=["cases"])
    async def list_cases(
        request: Request, _actor: str = Depends(authenticate)
    ) -> list[Case]:
        _s, case_store, _sched, _audit = deps(request)
        return case_store.list_cases()

    @app.get("/v1/cases/{case_id}", response_model=Case, tags=["cases"])
    async def get_case(
        case_id: str, request: Request, _actor: str = Depends(authenticate)
    ) -> Case:
        _s, case_store, _sched, _audit = deps(request)
        try:
            return case_store.get_case(case_id)
        except CaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.patch("/v1/cases/{case_id}", response_model=Case, tags=["cases"])
    async def update_case(
        case_id: str,
        req: CaseUpdateRequest,
        request: Request,
        actor: str = Depends(authenticate),
    ) -> Case:
        _s, case_store, _sched, audit = deps(request)
        try:
            case = case_store.update_case(
                case_id,
                name=req.name,
                description=req.description,
                status=req.status,
                subjects=req.subjects,
                tags=req.tags,
                notes=req.notes,
            )
        except CaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        audit.record("case_update", actor=actor, target=case_id)
        return case

    @app.delete("/v1/cases/{case_id}", status_code=204, tags=["cases"])
    async def delete_case(
        case_id: str, request: Request, actor: str = Depends(authenticate)
    ) -> None:
        _s, case_store, _sched, audit = deps(request)
        try:
            case_store.delete_case(case_id)
        except CaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        audit.record("case_delete", actor=actor, target=case_id)

    @app.post("/v1/cases/{case_id}/scan", response_model=UsernameScan, tags=["cases"])
    async def scan_in_case(
        case_id: str,
        req: ScanRequest,
        request: Request,
        actor: str = Depends(authenticate),
    ) -> UsernameScan:
        settings_, case_store, _sched, audit = deps(request)
        try:
            case_store.get_case(case_id)
        except CaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        result = await scan_username(
            req.username,
            catalog=catalog,
            sources=req.sources,
            categories=req.categories,
            min_reliability=req.min_reliability,
            settings=settings_,
            capture_evidence=req.capture_evidence,
        )
        if req.verify:
            result.verification = await verify_scan(
                result, settings=settings_, prefer_ai=req.prefer_ai
            )
        case_store.add_scan(result, case_id=case_id)
        audit.record(
            "case_scan",
            actor=actor,
            target=req.username,
            details={"case_id": case_id, "scan_id": result.scan_id},
        )
        return result

    @app.get("/v1/cases/{case_id}/scans", response_model=list[UsernameScan], tags=["cases"])
    async def list_case_scans(
        case_id: str, request: Request, _actor: str = Depends(authenticate)
    ) -> list[UsernameScan]:
        _s, case_store, _sched, _audit = deps(request)
        try:
            case_store.get_case(case_id)
        except CaseNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return case_store.list_scans(case_id=case_id)

    # --- schedules ------------------------------------------------------

    @app.post("/v1/schedules", response_model=Schedule, status_code=201, tags=["schedules"])
    async def create_schedule(
        req: ScheduleCreateRequest,
        request: Request,
        actor: str = Depends(authenticate),
    ) -> Schedule:
        _s, _case, schedule_store, audit = deps(request)
        schedule = schedule_store.create(
            req.username,
            req.interval_seconds,
            sources=req.sources,
            categories=req.categories,
            case_id=req.case_id,
            label=req.label,
        )
        audit.record(
            "schedule_create", actor=actor, target=req.username, details={"id": schedule.id}
        )
        return schedule

    @app.get("/v1/schedules", response_model=list[Schedule], tags=["schedules"])
    async def list_schedules(
        request: Request, _actor: str = Depends(authenticate)
    ) -> list[Schedule]:
        _s, _case, schedule_store, _audit = deps(request)
        return schedule_store.list_schedules()

    @app.delete("/v1/schedules/{schedule_id}", status_code=204, tags=["schedules"])
    async def delete_schedule(
        schedule_id: str, request: Request, actor: str = Depends(authenticate)
    ) -> None:
        _s, _case, schedule_store, audit = deps(request)
        schedule_store.delete(schedule_id)
        audit.record("schedule_delete", actor=actor, target=schedule_id)

    @app.post("/v1/schedules/run-due", response_model=list[RecheckResult], tags=["schedules"])
    async def run_due(
        request: Request, actor: str = Depends(authenticate)
    ) -> list[RecheckResult]:
        settings_, case_store, schedule_store, audit = deps(request)
        return await run_due_schedules(
            schedule_store,
            case_store=case_store,
            audit=audit,
            settings=settings_,
            actor=actor,
        )

    # --- audit ----------------------------------------------------------

    @app.get("/v1/audit", response_model=list[AuditEvent], tags=["audit"])
    async def audit_events(
        request: Request,
        limit: int = Query(default=100, ge=1, le=1000),
        _actor: str = Depends(authenticate),
    ) -> list[AuditEvent]:
        _s, _case, _sched, audit = deps(request)
        return audit.events(limit=limit)

    return app
