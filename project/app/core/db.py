"""Persistence factory and best-effort background-job infrastructure boundary."""

import logging
from collections.abc import AsyncIterator
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import BackgroundTasks, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from app.core.auth import CurrentUser, bearer, get_current_user, unauthorized
from app.core.config import Settings, get_settings

from app.shared.schemas.common import CountryRegion, SharedModel, StubResponse

logger = logging.getLogger("safestep.jobs")


class SupabaseNotConfiguredError(RuntimeError):
    """Typed configuration failure; contains no configuration values."""


async def get_user_rest_client(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncIterator[httpx.AsyncClient]:
    """Request-scoped Data API client that preserves the caller's RLS identity."""
    if credentials is None:
        raise unauthorized()
    origin = (settings.supabase_url or "").rstrip("/")
    key = settings.supabase_publishable_key
    try:
        parsed = urlsplit(origin)
        _ = parsed.port
        valid = (parsed.scheme == "https" and parsed.hostname
                 and not any((parsed.username, parsed.password, parsed.path,
                              parsed.query, parsed.fragment)))
    except ValueError:
        valid = False
    if not valid or key is None or not key.get_secret_value().strip():
        raise HTTPException(503, "Emergency contact storage is unavailable.")
    async with httpx.AsyncClient(
        base_url=f"{origin}/rest/v1/",
        headers={"apikey": key.get_secret_value(),
                 "Authorization": f"Bearer {credentials.credentials}"},
        timeout=10.0, trust_env=False, follow_redirects=False,
    ) as client:
        yield client


async def get_public_rest_client(
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncIterator[httpx.AsyncClient]:
    """Public capability reads use only the publishable key, never the admin key."""
    # Reuse the same validated origin rules as the authenticated client.
    origin = (settings.supabase_url or "").rstrip("/")
    key = settings.supabase_publishable_key
    try:
        parsed = urlsplit(origin)
        _ = parsed.port
        valid = (parsed.scheme == "https" and parsed.hostname
                 and not any((parsed.username, parsed.password, parsed.path,
                              parsed.query, parsed.fragment)))
    except ValueError:
        valid = False
    if not valid or key is None or not key.get_secret_value().strip():
        raise HTTPException(503, "Location sharing is temporarily unavailable.")
    async with httpx.AsyncClient(
        base_url=f"{origin}/rest/v1/", headers={"apikey": key.get_secret_value()},
        timeout=10.0, trust_env=False, follow_redirects=False,
    ) as client:
        yield client


def get_admin_client(*, postgrest_client_timeout: float = 120):
    """Backend-only privileged client. Never reuse a user's session here."""
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise SupabaseNotConfiguredError("Supabase admin configuration is missing")
    return create_client(
        settings.supabase_url, settings.supabase_secret_key.get_secret_value(),
        options=SyncClientOptions(
            auto_refresh_token=False,
            persist_session=False,
            postgrest_client_timeout=postgrest_client_timeout,
        ),
    )


class DatabaseClient(StubResponse):
    """Configuration-only descriptor; opens no connection and exposes no queries."""

    backend: Literal["supabase", "postgres"]


def get_db_client(backend: Literal["supabase", "postgres"] = "supabase") -> DatabaseClient:
    """Replace this factory with a real client after migrations and access rules exist."""
    return DatabaseClient(backend=backend)


class JobPayload(CountryRegion):
    """Reference-only payload; never pass report content or identity into jobs."""

    report_id: UUID


class JobReceipt(SharedModel):
    """Acknowledgement distinguishes best-effort execution from durable queuing."""

    name: Literal["report_analysis"]
    status: Literal["best_effort_scheduled"] = "best_effort_scheduled"


async def _run_report_analysis_job(name: str, payload_json: str) -> None:
    """Run the report worker after the HTTP response, with a reference-only payload."""
    payload = JobPayload.model_validate_json(payload_json)
    if name != "report_analysis":
        raise ValueError("Unsupported background job")
    try:
        # The report graph when REPORT_GRAPH_ENABLED (default), else the analysis job alone.
        from app.agents.orchestrator.report_pipeline import run_report_analysis

        await run_report_analysis(payload.report_id, payload.country, payload.region)
    except Exception:
        # Background failures must not expose diagnostics or affect the response.
        logger.warning("report_analysis_job_dispatch_failed report_id=%s", str(payload.report_id))


def enqueue_job(
    name: Literal["report_analysis"], payload: JobPayload, background_tasks: BackgroundTasks
) -> JobReceipt:
    """Schedule after the response; this is best-effort, not a durable queue.

    FastAPI BackgroundTasks is best effort and is lost on process termination.
    The scheduled payload contains only the report reference and jurisdiction.
    """
    background_tasks.add_task(_run_report_analysis_job, name, payload.model_dump_json())
    return JobReceipt(name=name)
