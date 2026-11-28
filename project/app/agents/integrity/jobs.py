"""Durable reference-only work queue; never log report content or diagnostics."""

import asyncio
import logging
from collections.abc import Callable
from uuid import UUID

from pydantic import Field

from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.missing_information import InformationModel
from app.agents.integrity.patterns import ReportPatternResult
from app.core.db import get_admin_client
from app.shared.schemas.case_record import CaseRecord, ReportRecord

POLL_SECONDS = 5
BATCH_SIZE = 10
logger = logging.getLogger("safestep")


class IntegrityJob(InformationModel):
    report_id: UUID
    country: str = Field(pattern=r"^[a-z]{2}$")
    region: str = Field(min_length=1, max_length=64)
    lease_token: UUID
    attempt: int = Field(ge=1, le=3, strict=True)


def process_next_report(*, client_factory: Callable = get_admin_client, agent_factory: Callable = IntegrityAgent) -> bool:
    """Claim at most one job. SQL leases bound retries and reject stale workers."""
    client = client_factory()
    data = client.rpc("claim_report_integrity_check", {}).execute().data
    if data is None:
        return False
    job = IntegrityJob.model_validate(data)
    try:
        rows = (client.table("reports").select("id,country,region,redacted_source_text")
                .eq("id", str(job.report_id)).eq("country", job.country).eq("region", job.region)
                .eq("status", "received").limit(1).execute().data)
        if not isinstance(rows, list) or len(rows) != 1:
            result = ReportPatternResult(status="unavailable", reason="PATTERN_CHECK_UNAVAILABLE")
        else:
            row = rows[0]
            if (str(UUID(row["id"])), row["country"], row["region"]) != (str(job.report_id), job.country, job.region):
                raise ValueError("invalid_job_report_scope")
            case = CaseRecord(id=str(job.report_id), country=job.country, region=job.region,
                report=ReportRecord(id=str(job.report_id), country=job.country, region=job.region,
                                    redacted_text=row["redacted_source_text"]))
            result = agent_factory().check_report_patterns(case)
            result = ReportPatternResult.model_validate(result.model_dump(warnings=False))
    except Exception:
        result = ReportPatternResult(status="unavailable", reason="PATTERN_CHECK_UNAVAILABLE")
    # Persistence errors propagate only to the fixed-event boundary below. An
    # interrupted worker's lease expires and SQL makes the job eligible again.
    client.rpc("finish_report_integrity_check", {
        "p_report_id": str(job.report_id), "p_lease_token": str(job.lease_token),
        "p_result": result.model_dump(mode="json"),
    }).execute()
    return True


async def run_integrity_batch(*, process: Callable = process_next_report, batch_size: int = BATCH_SIZE) -> None:
    try:
        for _ in range(batch_size):
            if not await asyncio.to_thread(process):
                break
    except Exception:
        logger.warning("report_integrity_processing_unavailable")


async def report_integrity_loop(stop: asyncio.Event) -> None:
    while not stop.is_set():
        await run_integrity_batch()
        try:
            await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
        except TimeoutError:
            pass
