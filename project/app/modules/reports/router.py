"""Owner D: report APIs; schedule reference-only work after sending the response."""

from fastapi import APIRouter, BackgroundTasks

from app.core.db import JobPayload, enqueue_job
from app.modules.reports import service
from app.modules.reports.schemas import ConsentRequest, FollowupRequest, ReportRequest, ReportResponse

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("", response_model=ReportResponse)
def intake(payload: ReportRequest, background_tasks: BackgroundTasks) -> ReportResponse:
    result = service.intake(payload)
    receipt = enqueue_job("report_analysis", JobPayload(
        record_id=result.id, country=result.country, region=result.region,
    ), background_tasks)
    return result.model_copy(update={"job_status": receipt.status})


@router.post("/{id}/followup", response_model=ReportResponse)
def followup(id: str, payload: FollowupRequest) -> ReportResponse:
    return service.followup(id, payload)


@router.post("/{id}/consent", response_model=ReportResponse)
def consent(id: str, payload: ConsentRequest) -> ReportResponse:
    return service.consent(id, payload)
