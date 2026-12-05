"""Owner D: owner-bound report APIs with safe, body-free error envelopes."""

import asyncio
import logging
from uuid import UUID, uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Request
from starlette.responses import JSONResponse, Response

from app.agents.incident_analysis.guidance import (
    ReportGuidanceResponse,
    build_guidance_service,
)
from app.core.auth import CurrentUser, require_role
from app.core.db import JobPayload, enqueue_job
from app.modules.reports import service
from app.modules.reports.prepare import PrepareError, build_prepare_coordinator, build_report_repository
from app.modules.reports.schemas import ConsentRequest, FollowupRequest, ReportResponse
from app.modules.reports.repository import ReportRepositoryError
from app.modules.reports.repository import owner_hash
from app.shared.schemas.reporting import ReportHistoryRequest, ReportHistoryResponse
from app.modules.reports.provider_tools import GroqTranscriber, ProviderAdapterError
from app.modules.reports.transcription import admission
from app.core.config import get_settings
from app.shared.schemas.reporting import ConsentChangeRequest, ConsentUpdateRequest, CreateReportRequest, ERROR_MESSAGE_KEYS, PrepareReportRequest, PreparationResponse, ReportReceipt, ReportScope, TapDetailsRequest

router = APIRouter(prefix="/reports", tags=["reports"])
MAX_PCM_BYTES = 10_000_000
_ANALYSIS_LOG = logging.getLogger("safestep.report_analysis")
_PREPARE_LOG = logging.getLogger("safestep.report_prepare")


_PREPARE_STATUS = {
    "VALIDATION_FAILED": 422, "REDACTED_TEXT_EMPTY": 422, "DISTRICT_INVALID": 422,
    "AUDIO_INVALID": 422, "AUDIO_TOO_LONG": 422, "AUDIO_FORMAT_UNSUPPORTED": 422,
    "COUNTRY_OR_REGION_INVALID": 422, "TRANSLATION_TOO_LONG": 422,
    "OPERATION_IN_PROGRESS": 409, "PREPARATION_STALE": 409, "PREPARATION_CONSUMED": 409,
    "REPORT_ALREADY_CREATED": 409, "REPORT_WITHDRAWN": 409, "PREPARATION_EXPIRED": 410, "RESOURCE_NOT_FOUND": 404,
    "IDEMPOTENCY_CONFLICT": 409,
    "TRANSLATION_FAILED": 502, "TRANSLATION_INVALID": 502,
    "NAME_REDACTION_FAILED": 502, "NAME_REDACTION_INVALID": 502,
    "PROCESSING_UNAVAILABLE": 503, "TRANSCRIPTION_FAILED": 502, "AUDIO_TOO_LARGE": 413, "STORAGE_UNAVAILABLE": 503,
    "PRIVACY_CONFIGURATION_UNAVAILABLE": 503, "PREPARE_TIMEOUT": 504,
}


def _prepare_error(error: PrepareError) -> JSONResponse:
    code = error.code if error.code in ERROR_MESSAGE_KEYS else "INTERNAL_ERROR"
    status = _PREPARE_STATUS.get(code, 500)
    # Log only the allowlisted contract code. Never attach exception objects,
    # request text, selected identifying spans, or the provider response.
    if status >= 500:
        _PREPARE_LOG.warning("report_processing_failed code=%s", code,
                             extra={"status_code": status})
    return JSONResponse(status_code=status, content={"error": {
        "code": code, "message_key": ERROR_MESSAGE_KEYS[code],
        "retryable": code in {"PREPARE_TIMEOUT", "PROCESSING_UNAVAILABLE", "STORAGE_UNAVAILABLE"},
    }}, headers={"Cache-Control": "no-store"})


def build_transcriber(): return GroqTranscriber(get_settings())


@router.post("/transcribe", responses={429: {"description": "Transcription limit"}})
async def transcribe_report(request: Request, sample_rate_hz: str | None = Header(default=None, alias="X-Sample-Rate-Hz"),
                            voice_language: str | None = Header(default=None, alias="X-Voice-Language"),
                            user: CurrentUser = Depends(require_role("traveller"))):
    """Memory-only raw PCM transcription. The returned transcript is unredacted."""
    settings = get_settings()
    try:
        rate = int(sample_rate_hz or "")
        if str(rate) != sample_rate_hz or voice_language not in {"si", "ta", "en"}: raise ValueError
    except ValueError:
        return _prepare_error(PrepareError("VALIDATION_FAILED"))
    length = request.headers.get("content-length")
    if length is not None:
        try:
            if int(length) > MAX_PCM_BYTES: return _prepare_error(PrepareError("AUDIO_TOO_LARGE"))
        except ValueError: return _prepare_error(PrepareError("VALIDATION_FAILED"))
    owner = owner_hash(user.id, settings.get_report_owner_pepper())
    if not await admission.acquire(owner, settings.transcription_rate_limit_per_window, settings.transcription_rate_limit_window_seconds):
        return JSONResponse(status_code=429, content={"error": {"code": "TRANSCRIPTION_RATE_LIMITED", "message_key": "reporting.errors.rateLimited", "retryable": True}}, headers={"Cache-Control": "no-store"})
    try:
        audio = bytearray()
        async for chunk in request.stream():
            if len(audio) + len(chunk) > MAX_PCM_BYTES: return _prepare_error(PrepareError("AUDIO_TOO_LARGE"))
            audio.extend(chunk)
        if len(audio) > rate * 2 * 55:
            return _prepare_error(PrepareError("AUDIO_TOO_LONG"))
        result = await build_transcriber().transcribe(bytes(audio), rate, voice_language)
        # A fresh id that ties the later voice prepare request to a transcription; nothing is stored.
        return {"transcription_id": str(uuid4()), "transcript": result.transcript, "segments": [{"start_seconds": s.start_seconds, "end_seconds": s.end_seconds, "avg_logprob": s.avg_logprob, "no_speech_prob": s.no_speech_prob, "needs_review": s.needs_review} for s in result.segments]}
    except ProviderAdapterError as error:
        code = error.code if error.code in {"AUDIO_INVALID", "AUDIO_TOO_LARGE", "AUDIO_TOO_LONG", "AUDIO_FORMAT_UNSUPPORTED", "NO_SPEECH"} else "PROCESSING_UNAVAILABLE" if error.code in {"PROCESSING_TIMEOUT", "PROCESSING_UNAVAILABLE"} else "TRANSCRIPTION_FAILED"
        return _prepare_error(PrepareError(code))
    finally:
        await admission.release(owner)


@router.post("/prepare", response_model=PreparationResponse, responses={
    409: {"description": "Operation conflict"}, 422: {"description": "Safe validation error"},
    502: {"description": "Privacy/translation processing failed"},
    503: {"description": "Privacy processing unavailable"}, 504: {"description": "Try again"},
})
async def prepare_report(
    payload: PrepareReportRequest,
    user: CurrentUser = Depends(require_role("traveller")),
) -> PreparationResponse | JSONResponse:
    """Prepare redacted content only; raw body fields never enter URLs/logs/DB."""
    try:
        coordinator = build_prepare_coordinator(user)
        return await coordinator.prepare(payload)
    except PrepareError as error:
        return _prepare_error(error)
    except Exception:
        # Do not reflect setup/library diagnostics: input or secrets can appear
        # in transitive exception text/tracebacks.
        return _prepare_error(PrepareError("INTERNAL_ERROR"))


def _idempotency_key(value: str | None) -> UUID:
    if not isinstance(value, str):
        raise PrepareError("VALIDATION_FAILED")
    try:
        key = UUID(value)
    except ValueError:
        raise PrepareError("VALIDATION_FAILED") from None
    if str(key) != value:
        raise PrepareError("VALIDATION_FAILED")
    return key


@router.post("", response_model=ReportReceipt, responses={
    409: {"description": "Idempotency or preparation conflict"},
    410: {"description": "Preparation expired"},
    422: {"description": "Safe validation error"}, 503: {"description": "Storage unavailable"},
})
async def create_report(
    payload: CreateReportRequest,
    background_tasks: BackgroundTasks,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    user: CurrentUser = Depends(require_role("traveller")),
) -> ReportReceipt | JSONResponse:
    """Consume one ready preparation; account identity is derived only from token."""
    try:
        key = _idempotency_key(idempotency_key)
        repository = build_report_repository(user)
        result = await asyncio.to_thread(repository.create_report_from_preparation, payload, idempotency_key=key)
        scope = ReportScope(country=payload.country, region=payload.region)
        receipt = await asyncio.to_thread(repository.get_report_receipt, scope, UUID(result["report_id"]))
        if result["created"] is True:
            try:
                enqueue_job(
                    "report_analysis",
                    JobPayload(report_id=receipt.report_id, country=scope.country, region=scope.region),
                    background_tasks,
                )
            except Exception:
                _ANALYSIS_LOG.warning(
                    "report_analysis_enqueue_failed report_id=%s", str(receipt.report_id),
                )
        return JSONResponse(status_code=201 if result["created"] else 200,
                            content=receipt.model_dump(mode="json"),
                            headers={"Location": f"/reports/{receipt.report_id}", "Cache-Control": "no-store"})
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_create(error))
    except Exception:
        return _prepare_error(PrepareError("INTERNAL_ERROR"))


def _repository_error_for_create(error: ReportRepositoryError) -> PrepareError:
    mapping = {
        "idempotency_conflict": "IDEMPOTENCY_CONFLICT", "preparation_expired": "PREPARATION_EXPIRED",
        "preparation_used": "PREPARATION_CONSUMED", "preparation_stale": "PREPARATION_STALE",
        "preparation_not_found": "RESOURCE_NOT_FOUND", "report_not_found": "RESOURCE_NOT_FOUND",
        "repository_invalid_input": "VALIDATION_FAILED", "policy_unavailable": "COUNTRY_OR_REGION_INVALID",
        "repository_unavailable": "STORAGE_UNAVAILABLE",
    }
    return PrepareError(mapping.get(error.code, "STORAGE_UNAVAILABLE"))


def _report_id(value: str) -> UUID:
    try:
        parsed = UUID(value)
    except ValueError:
        raise PrepareError("VALIDATION_FAILED") from None
    if str(parsed) != value:
        raise PrepareError("VALIDATION_FAILED")
    return parsed


def _repository_error_for_owner(error: ReportRepositoryError) -> PrepareError:
    if error.code == "report_not_found":
        return PrepareError("RESOURCE_NOT_FOUND")
    if error.code == "report_withdrawn":
        return PrepareError("REPORT_WITHDRAWN")
    return _repository_error_for_create(error)


@router.post("/history", response_model=ReportHistoryResponse)
async def report_history(payload: ReportHistoryRequest,
    user: CurrentUser = Depends(require_role("traveller"))) -> ReportHistoryResponse | JSONResponse:
    """Owner-only history; pagination data stays out of URLs and access logs."""
    try:
        repository = build_report_repository(user)
        result = await asyncio.to_thread(repository.list_owned_reports, payload)
        return JSONResponse(content=result.model_dump(mode="json"), headers={"Cache-Control": "no-store"})
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))
    except Exception:
        return _prepare_error(PrepareError("STORAGE_UNAVAILABLE"))


@router.get("/{report_id}", response_model=ReportReceipt)
async def get_report(report_id: str, user: CurrentUser = Depends(require_role("traveller"))) -> ReportReceipt | JSONResponse:
    try:
        repository = build_report_repository(user)
        return await asyncio.to_thread(repository.get_owned_report_receipt, _report_id(report_id))
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))


@router.get("/{report_id}/guidance", response_model=ReportGuidanceResponse)
async def get_report_guidance(
    report_id: str,
    response: Response,
    user: CurrentUser = Depends(require_role("traveller")),
) -> ReportGuidanceResponse | JSONResponse:
    try:
        repository, rid = build_report_repository(user), _report_id(report_id)
        scope = await asyncio.to_thread(repository.get_owned_report_scope, rid)
        inputs = await asyncio.to_thread(repository.get_report_guidance_inputs, scope, rid)
        result = await asyncio.to_thread(build_guidance_service().build_guidance, inputs)
        response.headers["Cache-Control"] = "no-store"
        return result
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))


@router.post("/{report_id}/withdraw", response_model=ReportReceipt)
async def withdraw_report(report_id: str, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                          user: CurrentUser = Depends(require_role("traveller"))) -> ReportReceipt | JSONResponse:
    try:
        repository, rid = build_report_repository(user), _report_id(report_id)
        scope = await asyncio.to_thread(repository.get_owned_report_scope, rid)
        await asyncio.to_thread(repository.withdraw_report, scope, rid, idempotency_key=_idempotency_key(idempotency_key), notice_version="v1", notice_locale="en")
        return await asyncio.to_thread(repository.get_report_receipt, scope, rid)
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))


@router.delete("/{report_id}", status_code=204, response_model=None)
async def delete_report(report_id: str, idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                        user: CurrentUser = Depends(require_role("traveller"))) -> Response | JSONResponse:
    try:
        repository, rid = build_report_repository(user), _report_id(report_id)
        scope = await asyncio.to_thread(repository.get_owned_report_scope, rid)
        await asyncio.to_thread(repository.delete_report, scope, rid, idempotency_key=_idempotency_key(idempotency_key))
        return Response(status_code=204, headers={"Cache-Control": "no-store"})
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))


@router.patch("/{report_id}/consent")
async def update_consent(report_id: str, payload: ConsentChangeRequest,
                         idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                         user: CurrentUser = Depends(require_role("traveller"))):
    try:
        repository, rid = build_report_repository(user), _report_id(report_id)
        scope = await asyncio.to_thread(repository.get_owned_report_scope, rid)
        request = ConsentUpdateRequest(choice="share_identity" if payload.share_identity else "anonymous",
                                       consent_notice_version=payload.notice_version, notice_locale=payload.notice_locale)
        result = await asyncio.to_thread(repository.update_report_consent, scope, rid, request,
                                         idempotency_key=_idempotency_key(idempotency_key))
        return {"consent_id": result["consent_id"], "replayed": result["replayed"]}
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))


@router.post("/{report_id}/details")
async def add_tap_details(report_id: str, payload: TapDetailsRequest, background_tasks: BackgroundTasks,
                          idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
                          user: CurrentUser = Depends(require_role("traveller"))):
    try:
        repository, rid = build_report_repository(user), _report_id(report_id)
        scope = await asyncio.to_thread(repository.get_owned_report_scope, rid)
        result = await asyncio.to_thread(repository.add_report_addition, scope, rid, payload,
                                         idempotency_key=_idempotency_key(idempotency_key))
        if result["created"]:
            # Migration 017 re-queued the analysis; run it now rather than at the
            # next stale sweep. Best effort: the sweep still catches it if lost.
            try:
                enqueue_job("report_analysis",
                            JobPayload(report_id=rid, country=scope.country, region=scope.region),
                            background_tasks)
            except Exception:
                _ANALYSIS_LOG.warning("report_reanalysis_enqueue_failed report_id=%s", str(rid))
        return {"addition_id": result["addition_id"], "created": result["created"], "kind": "tap_details"}
    except PrepareError as error:
        return _prepare_error(error)
    except ReportRepositoryError as error:
        return _prepare_error(_repository_error_for_owner(error))


@router.post("/{id}/followup", response_model=ReportResponse)
def followup(id: str, payload: FollowupRequest) -> ReportResponse:
    return service.followup(id, payload)


@router.post("/{id}/consent", response_model=ReportResponse)
def consent(id: str, payload: ConsentRequest) -> ReportResponse:
    return service.consent(id, payload)
