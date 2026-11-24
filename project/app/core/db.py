"""Owner D: stub persistence factory and background-job infrastructure boundary."""

import logging
from typing import Literal

from fastapi import BackgroundTasks

from app.shared.schemas.common import CountryRegion, StubResponse

logger = logging.getLogger("safestep.jobs")


class SupabaseNotConfiguredError(RuntimeError):
    """Typed configuration failure; contains no configuration values."""


def get_admin_client():
    """Backend-only privileged client. Never reuse a user's session here."""
    from supabase import create_client
    from supabase.lib.client_options import SyncClientOptions
    from app.core.config import get_settings

    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_secret_key:
        raise SupabaseNotConfiguredError("Supabase admin configuration is missing")
    return create_client(
        settings.supabase_url, settings.supabase_secret_key.get_secret_value(),
        options=SyncClientOptions(auto_refresh_token=False, persist_session=False),
    )


class DatabaseClient(StubResponse):
    """Configuration-only descriptor; opens no connection and exposes no queries."""

    backend: Literal["supabase", "postgres"]


def get_db_client(backend: Literal["supabase", "postgres"] = "supabase") -> DatabaseClient:
    """Replace this factory with a real client after migrations and access rules exist."""
    return DatabaseClient(backend=backend)


class JobPayload(CountryRegion):
    """Reference-only payload; never pass raw reports or identity into jobs."""

    record_id: str


class JobReceipt(StubResponse):
    """Acknowledgement explicitly distinguishes a placeholder from durable queuing."""

    name: Literal["report_analysis"]
    status: Literal["stub_scheduled"] = "stub_scheduled"


def _run_stub_job(name: str, payload_json: str) -> None:
    """Background placeholder; no agents, persistence, or external work yet."""
    JobPayload.model_validate_json(payload_json)
    logger.info("STUB: background job completed", extra={"job_name": name})


def enqueue_job(
    name: Literal["report_analysis"], payload: JobPayload, background_tasks: BackgroundTasks
) -> JobReceipt:
    """Schedule after the response; replace this function with a durable queue later.

    FastAPI BackgroundTasks is best effort and is lost on process termination.
    No job payload or result is retained in application memory between requests.
    """
    background_tasks.add_task(_run_stub_job, name, payload.model_dump_json())
    return JobReceipt(name=name)
