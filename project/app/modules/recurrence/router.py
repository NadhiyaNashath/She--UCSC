"""Service-only RPCs enforce jurisdiction; browser/mobile receive typed allowlists."""
from typing import Annotated
from datetime import date, datetime, time, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response

from app.core.auth import CurrentUser, require_role
from app.core.db import get_admin_client
from app.modules.authority.service import decode_cursor, encode_cursor, safe_reason
from app.modules.authority.repository import AuthorityError
from app.modules.recurrence.schemas import ActionRequest, PatternDetail, Patterns, Warnings

router = APIRouter(tags=["recurring incidents"])
Officer = Annotated[CurrentUser, Depends(require_role("officer"))]


def rpc(name, values):
    try:
        return get_admin_client(postgrest_client_timeout=20).rpc(name, values).execute().data
    except Exception as error:
        # Exact, content-free codes only. Never forward provider diagnostics.
        code = getattr(error, "message", "")
        status = {"case_not_found": 404, "no_jurisdiction": 403, "outside_jurisdiction": 403,
                  "invalid_input": 422, "pattern_changed": 409, "threshold_not_met": 409,
                  "idempotency_conflict": 409}.get(code, 503)
        message = "Refresh the pattern before recording this action" if status == 409 else "Recurring incident request unavailable"
        raise HTTPException(status, message, headers={"Cache-Control": "no-store"}) from None


@router.get("/authority/patterns", response_model=Patterns)
def list_patterns(response: Response, user: Officer, limit: int = Query(50, ge=1, le=100),
                  cursor: str | None = Query(None, min_length=1, max_length=200)):
    response.headers["Cache-Control"] = "no-store"
    try:
        position = decode_cursor(cursor)
    except AuthorityError:
        raise HTTPException(422, "Invalid cursor") from None
    page = Patterns.model_validate(rpc("authority_incident_patterns", {
        "p_officer_id": str(user.id), "p_limit": limit + 1,
        "p_after_updated": position[0].isoformat() if position else None,
        "p_after_id": str(position[1]) if position else None}))
    if len(page.items) > limit:
        page.items = page.items[:limit]
        page.next_cursor = encode_cursor(page.items[-1].updated_at, page.items[-1].id)
    return page


def timeline_page(value, limit=50):
    detail = PatternDetail.model_validate(value)
    if len(detail.reports) > limit:
        detail.reports = detail.reports[:limit]
        last = detail.reports[-1]
        detail.reports_next_cursor = encode_cursor(
            datetime.combine(last.incident_date or date.min, time.min, timezone.utc), last.report_id)
    return detail


@router.get("/authority/patterns/{pattern_id}", response_model=PatternDetail)
def get_pattern(pattern_id: UUID, response: Response, user: Officer,
                limit: int = Query(50, ge=1, le=100), cursor: str | None = Query(None, min_length=1, max_length=200)):
    response.headers["Cache-Control"] = "no-store"
    try:
        position = decode_cursor(cursor)
    except AuthorityError:
        raise HTTPException(422, "Invalid cursor") from None
    return timeline_page(rpc("authority_incident_pattern", {
        "p_officer_id": str(user.id), "p_pattern": str(pattern_id), "p_limit": limit + 1,
        "p_after_date": position[0].date().isoformat() if position else None,
        "p_after_id": str(position[1]) if position else None}), limit)


@router.post("/authority/patterns/{pattern_id}/actions", response_model=PatternDetail)
def act_pattern(pattern_id: UUID, payload: ActionRequest, response: Response, user: Officer,
                idempotency_key: Annotated[UUID, Header(alias="Idempotency-Key")]):
    response.headers["Cache-Control"] = "no-store"
    try:
        reason = safe_reason(payload.reason)
    except AuthorityError:
        raise HTTPException(422, "Invalid reason") from None
    return timeline_page(rpc("authority_act_incident_pattern", {
        "p_officer_id": str(user.id), "p_pattern": str(pattern_id), "p_action": payload.action,
        "p_reason": reason, "p_signature": payload.signature, "p_key": str(idempotency_key),
        "p_report": str(payload.report_id) if payload.report_id else None,
        "p_target": str(payload.target_report_id) if payload.target_report_id else None}))


@router.get("/recurring-incidents", response_model=Warnings)
def warnings(response: Response, country: str = Query("lk", pattern=r"^[a-z]{2}$"),
             region: str | None = Query(None, min_length=1, max_length=64)):
    response.headers["Cache-Control"] = "no-store"
    return Warnings.model_validate(rpc("public_incident_patterns", {"p_country": country, "p_region": region}))
