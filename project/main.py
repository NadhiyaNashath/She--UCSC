"""Owner D: SafeStep app factory, middleware, health, configuration, and routers."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.core.countries import CountryRecord, get_country
from app.core.logging import RequestIdMiddleware, configure_logging
from app.core.validation import request_validation_error_handler
from app.modules.authority.router import router as authority_router
from app.modules.auth.router import router as auth_router
from app.modules.emergency_contacts.router import router as emergency_contacts_router
from app.modules.hotspots.job import hotspot_refresh_loop
from app.modules.hotspots.router import router as hotspots_router
from app.modules.hotspots.service import hotspot_areas
from app.modules.journeys.cleanup import journey_purge_loop
from app.modules.journeys.config import require_tracking_page_base_url
from app.modules.journeys.router import router as journeys_router
from app.modules.reports.router import router as reports_router
from app.modules.recurrence.router import router as recurrence_router
from app.modules.recurrence.jobs import recurring_incident_loop
from app.agents.integrity.jobs import report_integrity_loop
from app.modules.reports.cleanup import report_analysis_sweep_loop, report_purge_loop
from app.modules.sos.router import router as sos_router
from app.modules.sos.router import location_router
from app.modules.support_resources.router import router as support_resources_router
from app.shared.schemas.common import StubResponse


logger = logging.getLogger("safestep.startup")


class RootResponse(StubResponse):
    message: str = "SafeStep API is running!"
    status: Literal["success"] = "success"


class HealthResponse(StubResponse):
    status: Literal["healthy"] = "healthy"


class CountryResponse(CountryRecord, StubResponse):
    """Stub API envelope with validated country configuration."""


def root() -> RootResponse:
    return RootResponse()


def health_check() -> HealthResponse:
    return HealthResponse()


def country_config(code: str) -> CountryResponse:
    try:
        return CountryResponse(**get_country(code).model_dump())
    except KeyError:
        raise HTTPException(status_code=404, detail="Country not configured") from None


@asynccontextmanager
async def lifespan(application: FastAPI):
    settings = get_settings()
    settings.validate_startup()
    require_tracking_page_base_url(settings.app_env)
    if settings.app_env != "test":
        for problem in settings.missing_service_keys():
            logger.warning("configuration: %s (see project/.env.example)", problem)
    stop = asyncio.Event()

    loops = [report_purge_loop, report_analysis_sweep_loop] if settings.report_purge_enabled else []
    if settings.report_integrity_enabled:
        loops.append(report_integrity_loop)
    if settings.report_recurrence_enabled:
        loops.append(recurring_incident_loop)
    loops += [journey_purge_loop, hotspot_refresh_loop]
    # Keep a reference to every task: the event loop holds only weak ones, so
    # an unreferenced background task can be garbage-collected mid-run.
    tasks = [asyncio.create_task(loop(stop)) for loop in loops]

    try:
        yield
    finally:
        stop.set()
        for task in tasks:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task


def create_app() -> FastAPI:
    """Build one stateless app with no connections or agent execution at startup."""
    settings = get_settings()
    configure_logging(settings.log_level)
    dev = settings.app_env == "dev"
    application = FastAPI(title="SafeStep", description="Backend API for SafeStep", version="0.1.0", lifespan=lifespan,
                          docs_url="/docs" if dev else None, redoc_url="/redoc" if dev else None,
                          openapi_url="/openapi.json" if dev else None)
    application.add_exception_handler(RequestValidationError, request_validation_error_handler)
    application.add_middleware(RequestIdMiddleware)
    # Added last, so it is the outermost middleware: every response, including
    # one produced by another middleware, gets the CORS headers.
    application.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                               allow_credentials=False,
                               allow_methods=["GET", "POST", "PATCH", "DELETE"],
                               # Idempotency-Key: the authority console sends one with each recorded action.
                               allow_headers=["Content-Type", "Authorization", "Idempotency-Key",
                                              *(["X-Dev-Role"] if dev else [])],
                               expose_headers=["X-Request-ID"])
    application.add_api_route("/", root, methods=["GET"], response_model=RootResponse)
    application.add_api_route("/health", health_check, methods=["GET"], response_model=HealthResponse)
    application.add_api_route("/config/country/{code}", country_config, methods=["GET"], response_model=CountryResponse)
    for router in (
        auth_router,
        emergency_contacts_router,
        journeys_router,
        hotspots_router,
        sos_router,
        location_router,
        reports_router,
        authority_router,
        recurrence_router,
        support_resources_router,
    ):
        application.include_router(router)
    # Owner A: journeys scores routes against published hotspot areas through the
    # shared HotspotSource contract, so neither module imports the other.
    application.state.hotspot_source = hotspot_areas
    return application


app = create_app()
