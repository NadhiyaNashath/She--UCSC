"""Backend-only reporting persistence, matching migrations 004/005/006.

No routes, providers or background work. Call synchronous methods off the event
loop. Supplied PreparedText must have passed the complete privacy pipeline;
schema validation cannot establish that names/addresses were removed.
Never join private ownership to officer queries, agents, cases or analytics.
"""

from dataclasses import dataclass
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import re
import secrets
from uuid import UUID
from typing import Literal

from pydantic import Field, ValidationError
from postgrest.exceptions import APIError

from app.core.auth import CurrentUser
from app.core.config import Settings, get_settings
from app.core.countries import get_country
from app.core.db import get_admin_client
from app.agents.incident_analysis.schemas import ReporterAnswer
from app.shared.schemas.report_agent_trace import ReportAgentTrace
from app.shared.schemas.reporting import (
    CoarseLocation, ConsentUpdateRequest, CreateReportRequest, DistrictLocation,
    FollowupAnswersPayload, FollowupQuestion, FollowupSkippedPayload, FollowupState, PreparedText, ReportingModel,
    Id, UtcTimestamp, ReferenceCode, PreparationResponse, ReportReceipt, ReportScope, TapDetailsRequest,
    ReportContextAssessment,
    ReportHistoryItem, ReportHistoryRequest, ReportHistoryResponse,
)


FIXED_DATABASE_ERRORS = frozenset({
    "follow_up_required",
    "operation_conflict", "draft_already_submitted", "revision_regressed",
    "operation_superseded", "lease_expired", "invalid_ttl", "preparation_not_found",
    "preparation_used", "preparation_expired", "preparation_stale", "report_not_found",
    "report_withdrawn", "identity_user_required", "idempotency_conflict",
    "question_set_not_found", "question_set_closed", "question_set_mismatch",
    "analysis_superseded",
})


class HistoryBatch(ReportingModel):
    items: list[ReportHistoryItem] = Field(max_length=51)


class HistoryCursor(ReportingModel):
    received_at: UtcTimestamp
    report_id: Id


class PrepareClaimResult(ReportingModel):
    state: Literal["in_progress", "completed", "failed", "superseded"]
    generation: int = Field(ge=1)
    lease_token: Id
    replayed: bool
    result_id: Id | None = None


class PublishResult(ReportingModel):
    preparation_id: Id
    expires_at: UtcTimestamp


class CreateResult(ReportingModel):
    report_id: Id
    reference_code: ReferenceCode
    created: bool


class ConsentResult(ReportingModel):
    consent_id: Id
    replayed: bool


class AdditionResult(ReportingModel):
    addition_id: Id
    created: bool


class WithdrawResult(ReportingModel):
    withdrawn: Literal[True]
    replayed: bool


class DeleteResult(ReportingModel):
    deleted: Literal[True]
    replayed: bool


_RESULT_MODELS = {
    "list_owned_reports": HistoryBatch,
    "publish_report_preparation_with_context": PublishResult,
    "create_report_with_context": CreateResult,
    "accept_prepare_operation": PrepareClaimResult, "publish_report_preparation": PublishResult,
    "create_report_from_preparation": CreateResult, "update_report_consent": ConsentResult,
    "add_report_addition": AdditionResult, "withdraw_report": WithdrawResult,
    "delete_report": DeleteResult,
}


class ReportRepositoryError(RuntimeError):
    """Internal code, not a public error envelope. Never includes DB diagnostics."""

    def __init__(self, code: str):
        allowed = FIXED_DATABASE_ERRORS | {
            "repository_unavailable", "repository_invalid_input", "policy_unavailable",
            "role_not_permitted", "reference_code_conflict",
        }
        self.code = code if code in allowed else "repository_unavailable"
        self.status_code = 404 if self.code in {
            "report_not_found", "preparation_not_found", "question_set_not_found",
        } else 503 if self.code in {"repository_unavailable", "policy_unavailable"} else 409
        if self.code == "repository_invalid_input":
            self.status_code = 422
        if self.code == "role_not_permitted":
            self.status_code = 403
        super().__init__(self.code)


def owner_hash(user_id: UUID | str, pepper: str) -> str:
    """Canonical verified UUID only. Never use this digest as a public identifier."""
    try:
        canonical = str(UUID(str(user_id)))
        if len(pepper) < 32:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ReportRepositoryError("repository_invalid_input") from None
    return hmac.new(pepper.encode("utf-8"), canonical.encode("ascii"), hashlib.sha256).hexdigest()


def _canonical_digest(safe_payload: dict) -> str:
    # Private helper: callers below construct safe data explicitly, never a raw
    # request, transcript, transient coordinates or a digest of those values.
    return hashlib.sha256(json.dumps(
        safe_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")).hexdigest()


def safe_payload_digest(payload: ReportingModel) -> str:
    """Only known storage-safe schemas; transient request models are forbidden."""
    allowed = (PreparedText, CreateReportRequest, ConsentUpdateRequest,
               TapDetailsRequest, FollowupAnswersPayload, FollowupSkippedPayload)
    if type(payload) not in allowed:
        raise ReportRepositoryError("repository_invalid_input")
    return _canonical_digest(_validated(payload, type(payload)).model_dump(mode="json", exclude_none=True))


def _validated(value, model):
    try:
        if type(value) is not model:
            raise ValueError
        return model.model_validate(value.model_dump(mode="python"))
    except (ValidationError, ValueError, TypeError):
        raise ReportRepositoryError("repository_invalid_input") from None


def _uuid(value: UUID) -> str:
    if type(value) is not UUID:
        raise ReportRepositoryError("repository_invalid_input")
    return str(value)


def _integer(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ReportRepositoryError("repository_invalid_input")
    return value


@dataclass(frozen=True)
class ReportingPolicy:
    """Trusted server configuration, never populate these sets from a request.

    Empty membership fails closed. Country config has no published timezone,
    notice or region registries yet; the future composition layer must supply
    reviewed values rather than infer them from GPS or accept arbitrary strings.
    """

    scopes: frozenset[tuple[str, str]] = frozenset()
    notices: frozenset[tuple[str, str, str]] = frozenset()  # country, version, locale
    timezones: frozenset[tuple[str, str]] = frozenset()


class ReportRepository:
    def __init__(self, user: CurrentUser, policy: ReportingPolicy, *, client=None, settings: Settings | None = None):
        if not isinstance(user, CurrentUser) or user.role != "traveller":
            raise ReportRepositoryError("role_not_permitted")
        self._user_id = UUID(_uuid(user.id))
        self._policy = policy
        config = settings if settings is not None else get_settings()
        self._owner = owner_hash(self._user_id, config.get_report_owner_pepper())
        # Lazy factory: configuration and validation failures cause no network call.
        self._client = client

    def _db(self):
        if self._client is None:
            try:
                self._client = get_admin_client()
            except Exception:
                raise ReportRepositoryError("repository_unavailable") from None
        return self._client

    def _scope(self, scope: ReportScope) -> dict:
        scope = _validated(scope, ReportScope)
        if (scope.country, scope.region) not in self._policy.scopes:
            raise ReportRepositoryError("policy_unavailable")
        try:
            get_country(scope.country)
        except (KeyError, ValueError, OSError):
            raise ReportRepositoryError("policy_unavailable") from None
        return {"p_owner_hash": self._owner, "p_country": scope.country, "p_region": scope.region}

    def consume_report_quota(
        self, action: str, *, per_hour: int, per_day: int, idempotency_key: UUID | None = None,
    ) -> bool:
        """Count one prepare or create for this owner (migration 021). False when over the limit.
        A create retried with an Idempotency-Key this owner already used is not counted."""
        if action not in ("prepare", "create"):
            raise ReportRepositoryError("repository_invalid_input")
        try:
            result = self._db().rpc("consume_report_attempt", {
                "p_owner_hash": self._owner, "p_action": action,
                "p_max_per_hour": per_hour, "p_max_per_day": per_day,
                "p_idempotency_key": None if idempotency_key is None else str(idempotency_key),
            }).execute().data
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None
        if not isinstance(result, bool):
            raise ReportRepositoryError("repository_unavailable")
        return result

    def _notice(self, country, version, locale):
        if (country, version, locale) not in self._policy.notices:
            raise ReportRepositoryError("policy_unavailable")

    def _rpc(self, name, args, *, reference_retry=False):
        try:
            result = self._db().rpc(name, args).execute().data
            if not isinstance(result, dict):
                raise ValueError
            return _RESULT_MODELS[name].model_validate(result).model_dump(mode="json", exclude_unset=True)
        except APIError as exc:
            # Never log/return exception text, SQL DETAIL (may contain text or
            # coordinates), headers, traceback, owner hash or provider bodies.
            code = exc.message if exc.code == "P0001" and exc.message in FIXED_DATABASE_ERRORS else "repository_unavailable"
            if code == "follow_up_required":
                code = "repository_invalid_input"
            if reference_retry and exc.code == "23505" and re.fullmatch(
                r'duplicate key value violates unique constraint "reports_reference_code_key"', exc.message or ""
            ):
                code = "reference_code_conflict"
            raise ReportRepositoryError(code) from None
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def accept_prepare_operation(self, scope: ReportScope, *, draft_id: UUID, operation_id: UUID,
                                 source_revision: int, lease_seconds: int = 60):
        return self._rpc("accept_prepare_operation", {
            **self._scope(scope), "p_draft_id": _uuid(draft_id), "p_operation_id": _uuid(operation_id),
            "p_source_revision": _integer(source_revision, 1, 2147483647),
            "p_lease_seconds": _integer(lease_seconds, 1, 300),
        })

    def publish_report_preparation(self, scope: ReportScope, *, draft_id: UUID, operation_id: UUID,
                                   generation: int, lease_token: UUID, source_revision: int,
                                   input_method: str, text: PreparedText,
                                   location: DistrictLocation | CoarseLocation | None = None,
                                   context: ReportContextAssessment | None = None):
        args = self._scope(scope)
        text = _validated(text, PreparedText)
        if input_method not in {"text", "voice"}:
            raise ReportRepositoryError("repository_invalid_input")
        if location is not None:
            if type(location) not in (DistrictLocation, CoarseLocation):
                raise ReportRepositoryError("repository_invalid_input")
            location = _validated(location, type(location))
            if isinstance(location, DistrictLocation) and location.district_id not in get_country(scope.country).districts:
                raise ReportRepositoryError("repository_invalid_input")
        # Only a reviewed coarsening tool may construct CoarseLocation. No raw
        # coordinate request model or dict is accepted by this persistence API.
        flat = {"location_kind": None, "district_id": None, "grid_id": None,
                "centroid_latitude": None, "centroid_longitude": None, "resolution_m": None}
        if location is not None:
            stored = location.model_dump(mode="json")
            flat.update({"location_kind": stored.pop("kind"), **stored})
        context = ReportContextAssessment() if context is None else _validated(context, ReportContextAssessment)
        return self._rpc("publish_report_preparation_with_context", {
            "p_context": context.model_dump(mode="json"),
            **args, "p_draft_id": _uuid(draft_id), "p_operation_id": _uuid(operation_id),
            "p_generation": _integer(generation, 1, 9223372036854775807), "p_lease_token": _uuid(lease_token),
            "p_source_revision": _integer(source_revision, 1, 2147483647), "p_input_method": input_method,
            "p_redacted_source": text.redacted_source_text, "p_english_text": text.english_text,
            "p_language": text.language, "p_language_source": text.language_source,
            "p_translation_status": text.translation_status,
            # The deployed function permits 60 seconds through 24 hours. The
            # prepare contract deliberately selects a shorter 30-minute ready
            # lifetime rather than inheriting its 24-hour SQL default.
            **{f"p_{key}": value for key, value in flat.items()}, "p_ttl_seconds": 1800,
        })

    def create_report_from_preparation(self, request: CreateReportRequest, *, idempotency_key: UUID):
        request = _validated(request, CreateReportRequest)
        scope = ReportScope(country=request.country, region=request.region)
        args = self._scope(scope)
        self._notice(request.country, request.consent_notice_version, request.notice_locale)
        time = request.time
        if time and time.timezone and (len(time.timezone) > 64 or
                (request.country, time.timezone) not in self._policy.timezones):
            raise ReportRepositoryError("policy_unavailable")
        args.update({
            "p_street_lighting": request.street_lighting,
            "p_preparation_id": str(request.preparation_id), "p_idempotency_key": _uuid(idempotency_key),
            "p_payload_digest": safe_payload_digest(request), "p_source_revision": request.source_revision,
            "p_subject": request.subject, "p_time_period": time.period if time else "unknown",
            "p_incident_date": time.date.isoformat() if time and time.date else None,
            "p_incident_clock_time": time.clock_time if time else None,
            "p_incident_timezone": time.timezone if time else None,
            "p_share_identity": request.identity_sharing == "share_identity",
            "p_notice_version": request.consent_notice_version, "p_notice_locale": request.notice_locale,
            "p_user_id": str(self._user_id) if request.identity_sharing == "share_identity" else None,
        })
        for attempt in range(2):
            args["p_reference_code"] = "SS-" + secrets.token_hex(8).upper()
            try:
                return self._rpc("create_report_with_context", dict(args), reference_retry=True)
            except ReportRepositoryError as exc:
                if exc.code != "reference_code_conflict" or attempt == 1:
                    raise

    def update_report_consent(self, scope: ReportScope, report_id: UUID, request: ConsentUpdateRequest,
                              *, idempotency_key: UUID):
        args = self._scope(scope)
        request = _validated(request, ConsentUpdateRequest)
        self._notice(scope.country, request.consent_notice_version, request.notice_locale)
        return self._rpc("update_report_consent", {
            **args, "p_report_id": _uuid(report_id), "p_idempotency_key": _uuid(idempotency_key),
            "p_payload_digest": safe_payload_digest(request), "p_share_identity": request.choice == "share_identity",
            "p_notice_version": request.consent_notice_version, "p_notice_locale": request.notice_locale,
            "p_user_id": str(self._user_id) if request.choice == "share_identity" else None,
        })

    def add_report_addition(self, scope: ReportScope, report_id: UUID,
                            payload: TapDetailsRequest | FollowupAnswersPayload | FollowupSkippedPayload,
                            *, idempotency_key: UUID, question_set_id: UUID | None = None):
        kinds = {TapDetailsRequest: "tap_details", FollowupAnswersPayload: "followup_answers",
                 FollowupSkippedPayload: "followup_skipped"}
        if type(payload) not in kinds:
            raise ReportRepositoryError("repository_invalid_input")
        payload = _validated(payload, type(payload))
        stored = payload.model_dump(mode="json", exclude_none=True)
        question_set_id = stored.get("question_set_id") or (None if question_set_id is None else _uuid(question_set_id))
        kind = kinds[type(payload)]
        if kind == "followup_answers":
            stored.pop("question_set_id", None)  # 004 permits it only as the FK column.
        if len(json.dumps(stored, ensure_ascii=False).encode("utf-8")) > 8192:
            raise ReportRepositoryError("repository_invalid_input")
        args = self._scope(scope)
        if kind != "tap_details":
            question_set_id = self._check_followup(scope, report_id, payload, question_set_id)
        return self._rpc("add_report_addition", {
            **args, "p_report_id": _uuid(report_id), "p_idempotency_key": _uuid(idempotency_key),
            "p_payload_digest": _canonical_digest({"kind": kind, "payload": payload.model_dump(mode="json", exclude_none=True)}),
            "p_kind": kind, "p_question_set_id": question_set_id, "p_payload": stored,
        })

    def _check_followup(self, scope, report_id, payload, question_set_id):
        """Validate issued question membership before SQL; SQL locks round/state.

        Answered/skipped sets retain questions so an idempotent retry can still
        reach the RPC replay path. Do not allocate a new round on a read.
        """
        try:
            db = self._db()
            owner = db.table("report_owners").select("report_id").eq("report_id", _uuid(report_id)).eq(
                "owner_hash", self._owner
            ).eq("country", scope.country).eq("region", scope.region).limit(1).execute().data
            if not owner:
                raise ReportRepositoryError("report_not_found")
            sets_query = db.table("report_followups").select("id,round,questions").eq(
                "report_id", str(report_id)
            ).eq("country", scope.country).eq(
                "region", scope.region
            ).eq("round", payload.round)
            if question_set_id is not None:
                sets_query = sets_query.eq("id", str(question_set_id))
            sets = sets_query.limit(1).execute().data
            if not sets:
                raise ReportRepositoryError("question_set_not_found")
            issued = sets[0]
            if issued["round"] != payload.round:
                raise ReportRepositoryError("question_set_mismatch")
            questions = [FollowupQuestion.model_validate(q) for q in issued["questions"]]
            if not 1 <= len(questions) <= 3 or len({q.question_id for q in questions}) != len(questions):
                raise ValueError
            if isinstance(payload, FollowupAnswersPayload):
                by_id = {q.question_id: q for q in questions}
                total_source = total_english = 0
                for answer in payload.answers:
                    question = by_id.get(answer.question_id)
                    if question is None:
                        raise ReportRepositoryError("question_set_mismatch")
                    option = getattr(answer, "option_id", None)
                    if option is not None:
                        if question.answer_type != "single_choice" or option not in {o.option_id for o in question.options or []}:
                            raise ReportRepositoryError("question_set_mismatch")
                    else:
                        if question.answer_type != "text":
                            raise ReportRepositoryError("question_set_mismatch")
                        total_source += len(answer.redacted_source_text)
                        total_english += len(answer.english_text)
                if max(total_source, total_english) > 2000:
                    raise ReportRepositoryError("repository_invalid_input")
            return issued["id"]
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def withdraw_report(self, scope: ReportScope, report_id: UUID, *, idempotency_key: UUID,
                        notice_version: str, notice_locale: str):
        args = self._scope(scope)
        self._notice(scope.country, notice_version, notice_locale)
        return self._rpc("withdraw_report", {
            **args, "p_report_id": _uuid(report_id), "p_idempotency_key": _uuid(idempotency_key),
            "p_notice_version": notice_version, "p_notice_locale": notice_locale,
            "p_payload_digest": _canonical_digest({"notice_version": notice_version, "notice_locale": notice_locale}),
        })

    def delete_report(self, scope: ReportScope, report_id: UUID, *, idempotency_key: UUID):
        return self._rpc("delete_report", {
            **self._scope(scope), "p_report_id": _uuid(report_id), "p_idempotency_key": _uuid(idempotency_key),
            "p_payload_digest": _canonical_digest({"operation": "delete"}),
        })

    def get_preparation(self, scope: ReportScope, preparation_id: UUID) -> PreparationResponse:
        """Owner-only ready content for replay; expiry/consumption is enforced by SQL create."""
        self._scope(scope)
        try:
            rows = self._db().table("report_preparations").select(
                "id,draft_id,source_revision,country,region,created_at,expires_at,"
                "redacted_source_text,english_text,language,language_source,translation_status,"
                "location_kind,district_id,grid_id,centroid_latitude,centroid_longitude,resolution_m,integrity_context"
            ).eq("id", _uuid(preparation_id)).eq("owner_hash", self._owner).eq(
                "country", scope.country
            ).eq("region", scope.region).limit(1).execute().data
            if not rows:
                raise ReportRepositoryError("preparation_not_found")
            row = dict(rows[0])
            row["preparation_id"] = row.pop("id")
            row["status"] = "ready"
            _nest_location(row)
            result = PreparationResponse.model_validate(row)
            from datetime import datetime, timezone
            if result.expires_at <= datetime.now(timezone.utc):
                raise ReportRepositoryError("preparation_expired")
            return result
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def get_report_receipt(self, scope: ReportScope, report_id: UUID) -> ReportReceipt:
        """No officer use, no identity-vault join; not-owned and missing are identical."""
        self._scope(scope)
        rid = _uuid(report_id)
        try:
            db = self._db()
            owners = db.table("report_owners").select("report_id").eq("report_id", rid).eq(
                "owner_hash", self._owner
            ).eq("country", scope.country).eq("region", scope.region).limit(1).execute().data
            if not owners:
                raise ReportRepositoryError("report_not_found")
            rows = db.table("reports").select(
                "id,reference_code,country,region,status,received_at,source_revision,input_method,subject,"
                "redacted_source_text,english_text,language,language_source,translation_status,"
                "time_period,incident_date,incident_clock_time,incident_timezone,location_kind,"
                "district_id,grid_id,centroid_latitude,centroid_longitude,resolution_m"
            ).eq("id", rid).eq("country", scope.country).eq("region", scope.region).limit(1).execute().data
            if not rows:
                raise ReportRepositoryError("report_not_found")
            consents = db.table("report_consents").select(
                "choice,consent_notice_version,notice_locale,decided_at"
            ).eq("report_id", rid).eq("country", scope.country).eq("region", scope.region).order(
                "decision_number", desc=True
            ).limit(1).execute().data
            if not consents:
                raise ValueError
            row = dict(rows[0])
            row["report_id"] = row.pop("id")
            clock = row.pop("incident_clock_time")
            if clock is not None:
                if not re.fullmatch(r"\d{2}:\d{2}:00(?:\.0+)?", clock):
                    raise ValueError
                clock = clock[:5]
            row["time"] = {"period": row.pop("time_period"), "date": row.pop("incident_date"),
                           "clock_time": clock, "timezone": row.pop("incident_timezone")}
            row["consent"] = dict(consents[0])
            _nest_location(row)
            return ReportReceipt.model_validate(row)
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def get_followup_state(self, scope: ReportScope, report_id: UUID) -> FollowupState:
        """The reporter's current follow-up questions (round 1), owner-checked.

        ready: questions to answer; complete: answered, skipped, or nothing to ask;
        pending: the analysis has not finished; unavailable: no questions can be asked."""
        rid = _uuid(report_id)
        try:
            db = self._db()
            owner = db.table("report_owners").select("report_id").eq("report_id", rid).eq(
                "owner_hash", self._owner).eq("country", scope.country).eq("region", scope.region).limit(1).execute().data
            if not owner:
                raise ReportRepositoryError("report_not_found")
            sets = db.table("report_followups").select("id,round,state,questions").eq("report_id", rid).eq(
                "country", scope.country).eq("region", scope.region).order("round").execute().data or []
            closed = [row for row in sets if row.get("state") in ("answered", "skipped")]
            ready = next((row for row in sets if row.get("state") == "ready"), None)
            if ready is not None:
                return FollowupState.model_validate({
                    "report_id": rid, "state": "ready", "rounds_used": len(closed), "round": ready["round"],
                    "question_set_id": ready["id"], "questions": ready["questions"]})
            if closed:
                return FollowupState.model_validate({
                    "report_id": rid, "state": "complete", "rounds_used": len(closed), "questions": []})
            if sets:  # cancelled or unavailable
                return FollowupState.model_validate({
                    "report_id": rid, "state": "unavailable", "rounds_used": 0, "questions": []})
            analysis = db.table("report_analyses").select("state,missing_details").eq("report_id", rid).eq(
                "country", scope.country).eq("region", scope.region).limit(1).execute().data
            row = analysis[0] if analysis else {}
            if row.get("state") == "completed" and not row.get("missing_details"):
                state = "complete"  # nothing was missing, so nothing to ask
            elif row.get("state") == "failed":
                state = "unavailable"
            else:
                state = "pending"  # analysing, or questions about to be issued
            return FollowupState.model_validate({
                "report_id": rid, "state": state, "rounds_used": 0, "questions": [],
                **({"retry_after_seconds": 30} if state == "pending" else {})})
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def get_owned_report_scope(self, report_id: UUID) -> ReportScope:
        """Resolve immutable scope only through the private owner mapping."""
        rid = _uuid(report_id)
        try:
            rows = self._db().table("report_owners").select("country,region").eq(
                "report_id", rid).eq("owner_hash", self._owner).limit(1).execute().data
            if not rows:
                raise ReportRepositoryError("report_not_found")
            return ReportScope.model_validate(rows[0])
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def list_owned_reports(self, request: ReportHistoryRequest) -> ReportHistoryResponse:
        request = _validated(request, ReportHistoryRequest)
        cursor = None
        if request.cursor:
            try:
                raw = base64.b64decode(request.cursor + '=' * (-len(request.cursor) % 4), altchars=b'-_', validate=True)
                values = json.loads(raw)
                if not isinstance(values, list) or len(values) != 2:
                    raise ValueError
                cursor = HistoryCursor.model_validate({"received_at": values[0], "report_id": values[1]})
            except Exception:
                raise ReportRepositoryError("repository_invalid_input") from None
        batch = self._rpc("list_owned_reports", {
            "p_owner_hash": self._owner, "p_limit": request.limit + 1,
            "p_before_received_at": cursor.received_at.isoformat() if cursor else None,
            "p_before_id": str(cursor.report_id) if cursor else None,
        })
        items = [ReportHistoryItem.model_validate(item) for item in batch["items"]]
        selected = items[:request.limit]
        next_cursor = None
        if len(items) > request.limit and selected:
            last = selected[-1]
            value = json.dumps([last.received_at.isoformat(), str(last.report_id)], separators=(',', ':'))
            next_cursor = base64.urlsafe_b64encode(value.encode()).decode().rstrip('=')
        return ReportHistoryResponse(items=selected, next_cursor=next_cursor)

    def get_owned_report_receipt(self, report_id: UUID) -> ReportReceipt:
        scope = self.get_owned_report_scope(report_id)
        return self.get_report_receipt(scope, report_id)

    def get_report_guidance_inputs(self, scope: ReportScope, report_id: UUID) -> "ReportGuidanceInputs":
        """Read only non-text guidance metadata (language and stored reference IDs) for an owned report."""
        scope = _validated(scope, ReportScope)
        try:
            report_rows = self._db().table("reports").select("status,language").eq("id", _uuid(report_id)).eq("country", scope.country).eq("region", scope.region).limit(1).execute().data
            if not report_rows:
                raise ReportRepositoryError("report_not_found")
            report_row = report_rows[0]
            if report_row.get("status") != "received":
                raise ReportRepositoryError("report_withdrawn")
            analysis_rows = self._db().table("report_analyses").select(
                "state,incident_type,referral_categories,referral_resource_ids,legal_source_ids"
            ).eq("report_id", _uuid(report_id)).eq("country", scope.country).eq("region", scope.region).limit(1).execute().data
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None
        analysis_row = analysis_rows[0] if analysis_rows else {}
        return ReportGuidanceInputs.model_validate({
            "analysis_state": analysis_row.get("state") or "pending",
            "incident_type": analysis_row.get("incident_type"),
            "language": report_row.get("language") or "unknown",
            "referral_categories": analysis_row.get("referral_categories") or [],
            "referral_resource_ids": analysis_row.get("referral_resource_ids") or [],
            "legal_source_ids": analysis_row.get("legal_source_ids") or [],
        })


def _nest_location(row: dict) -> None:
    kind = row["location_kind"]
    fields = {key: row.pop(key) for key in (
        "district_id", "grid_id", "centroid_latitude", "centroid_longitude", "resolution_m"
    )}
    if kind is None:
        if any(value is not None for value in fields.values()):
            raise ValueError
        row["location"] = None
    else:
        row["location"] = {"kind": kind, **{key: value for key, value in fields.items() if value is not None}}


def purge_expired_report_data(*, batch: int = 1000, client=None):
    """One bounded admin sweep, no startup hook or schedule in R1."""
    batch = _integer(batch, 1, 1000)
    try:
        db = client if client is not None else get_admin_client()
        result = db.rpc("purge_expired_report_data", {"p_batch": batch}).execute().data
        keys = {"preparations", "draft_state", "idempotency", "claims", "tombstones", "outbox"}
        if not isinstance(result, dict) or set(result) != keys or any(
            type(count) is not int or not 0 <= count <= batch for count in result.values()
        ):
            raise ValueError
        return result
    except Exception:
        raise ReportRepositoryError("repository_unavailable") from None


class AnalysisStartResult(ReportingModel):
    state: Literal["pending", "completed", "failed"]
    generation_token: Id


class PreviousAnalysis(ReportingModel):
    """The completed result a tap-details re-run must not go below."""

    incident_type: str
    severity: Literal["low", "medium", "high", "unknown"]
    red_flags: list[str] = Field(default_factory=list, max_length=7)


class ReportAnalysisInput(ReportingModel):
    english_text: str = Field(min_length=1, max_length=2000)
    redacted_source_text: str = Field(min_length=1, max_length=2000)
    subject: Literal["me", "someone_else"]
    time_period: Literal["morning", "afternoon", "evening", "night", "late_night", "unknown"]
    language: Literal["si", "ta", "en", "si_en", "ta_en", "unknown"]
    # Tap details merged across additions (latest answer per field), informative answers only.
    tap_details: dict[str, str] | None = None
    # Set only on a re-run whose previous run completed (migration 017).
    previous: PreviousAnalysis | None = None
    # The reporter's answers to follow-up questions, in English (migration 022).
    reporter_answers: list[ReporterAnswer] | None = None


class StaleAnalysisReference(ReportingModel):
    report_id: Id
    country: str
    region: str = Field(min_length=1, max_length=64)


class ReportGuidanceInputs(ReportingModel):
    analysis_state: Literal["pending", "completed", "failed"]
    language: str
    incident_type: str | None = None
    referral_categories: list[str] = Field(default_factory=list, max_length=7)
    referral_resource_ids: list[str] = Field(default_factory=list, max_length=60)
    legal_source_ids: list[str] = Field(default_factory=list, max_length=10)


class ReportAnalysisRepository:
    """Service-role access for analysis RPCs and the report's non-identity fields."""

    def __init__(self, *, client=None):
        self._client = client

    def _db(self):
        if self._client is None:
            try:
                self._client = get_admin_client()
            except Exception:
                raise ReportRepositoryError("repository_unavailable") from None
        return self._client

    def _rpc(self, name: str, args: dict):
        try:
            result = self._db().rpc(name, args).execute().data
            if not isinstance(result, dict):
                raise ValueError
            return result
        except APIError as exc:
            code = exc.message if exc.code == "P0001" and exc.message in FIXED_DATABASE_ERRORS else "repository_unavailable"
            raise ReportRepositoryError(code) from None
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    @staticmethod
    def _scope(report_id: UUID, country: str, region: str) -> dict:
        try:
            if not isinstance(report_id, UUID):
                report_id = UUID(str(report_id))
            scope = ReportScope.model_validate({"country": country, "region": region})
        except (TypeError, ValueError, ValidationError):
            raise ReportRepositoryError("repository_invalid_input") from None
        return {"p_report_id": str(report_id), "p_country": scope.country, "p_region": scope.region}

    def start_report_analysis(self, report_id: UUID, country: str, region: str) -> AnalysisStartResult:
        result = self._rpc("start_report_analysis", self._scope(report_id, country, region))
        try:
            return AnalysisStartResult.model_validate(result)
        except ValidationError:
            raise ReportRepositoryError("repository_unavailable") from None

    def get_report_analysis_input(self, report_id: UUID, country: str, region: str) -> ReportAnalysisInput:
        scope = self._scope(report_id, country, region)
        try:
            rows = self._db().table("reports").select(
                "status,english_text,redacted_source_text,subject,time_period,language"
            ).eq("id", scope["p_report_id"]).eq("country", country).eq("region", region).limit(1).execute().data
            if not rows:
                raise ReportRepositoryError("report_not_found")
            row = rows[0]
            if row.get("status") != "received":
                raise ReportRepositoryError("report_withdrawn")
            return ReportAnalysisInput.model_validate({
                "english_text": row["english_text"],
                "redacted_source_text": row["redacted_source_text"],
                "subject": row["subject"],
                "time_period": row["time_period"],
                "language": row["language"],
                "tap_details": self._optional(self._tap_details, scope, country, region),
                "previous": self._optional(self._previous_analysis, scope, country, region),
                # Read last: before migration 022, or with no answers, this is simply None.
                "reporter_answers": self._optional(self._reporter_answers, scope, country, region),
            })
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    @staticmethod
    def _optional(read, *args):
        # Context for the analysis, never a reason to fail it: before migration
        # 017 the re-run columns do not exist, and tap details are optional.
        try:
            return read(*args)
        except Exception:
            return None

    def _tap_details(self, scope: dict, country: str, region: str) -> dict[str, str] | None:
        rows = self._db().table("report_additions").select("payload,created_at").eq(
            "report_id", scope["p_report_id"]).eq("country", country).eq("region", region).eq(
            "kind", "tap_details").order("created_at").limit(20).execute().data
        merged: dict[str, str] = {}
        for item in rows or []:
            payload = item.get("payload") if isinstance(item, dict) else None
            if isinstance(payload, dict):
                merged.update({k: v for k, v in payload.items()
                               if k in ("lighting", "crowd", "setting", "transport") and isinstance(v, str)})
        return merged or None

    def _reporter_answers(self, scope: dict, country: str, region: str) -> list[dict] | None:
        """Answers chosen to the issued questions, read through their English copy (022).
        'Not sure' answers and anything that does not match an issued option are dropped."""
        db = self._db()
        additions = db.table("report_additions").select("question_set_id,payload").eq(
            "report_id", scope["p_report_id"]).eq("country", country).eq("region", region).eq(
            "kind", "followup_answers").order("created_at").limit(5).execute().data or []
        answers: list[dict] = []
        for addition in additions:
            sets = db.table("report_followups").select("questions_en").eq(
                "id", addition.get("question_set_id")).eq("report_id", scope["p_report_id"]).limit(1).execute().data
            english = {q.get("question_id"): q for q in ((sets[0].get("questions_en") if sets else None) or [])}
            for answer in (addition.get("payload") or {}).get("answers") or []:
                question = english.get(answer.get("question_id"))
                option_id = answer.get("option_id")
                if question is None or not option_id or option_id == "not_sure":
                    continue
                label = next((o.get("label") for o in question.get("options") or [] if o.get("option_id") == option_id), None)
                if label:
                    answers.append(ReporterAnswer.model_validate({
                        "field": question.get("field"), "question": question.get("prompt"), "answer": label,
                    }).model_dump())
        return answers[:5] or None

    def get_followup_inputs(self, report_id: UUID, country: str, region: str) -> dict | None:
        """What issuing follow-up questions needs; None when none should be issued:
        the analysis is not completed, nothing is missing, or questions were already issued."""
        scope = self._scope(report_id, country, region)
        try:
            db = self._db()
            if db.table("report_followups").select("id").eq("report_id", scope["p_report_id"]).limit(1).execute().data:
                return None
            analysis = db.table("report_analyses").select("state,incident_type,missing_details").eq(
                "report_id", scope["p_report_id"]).eq("country", country).eq("region", region).limit(1).execute().data
            if not analysis or analysis[0].get("state") != "completed" or not analysis[0].get("missing_details"):
                return None
            report = db.table("reports").select(
                "status,english_text,language,time_period,incident_date,incident_clock_time").eq(
                "id", scope["p_report_id"]).eq("country", country).eq("region", region).limit(1).execute().data
            if not report or report[0].get("status") != "received":
                return None
            row = report[0]
            return {"english_text": row["english_text"], "language": row.get("language"),
                    "incident_type": analysis[0].get("incident_type") or "unknown",
                    "missing_details": list(analysis[0]["missing_details"]),
                    # The reporter already chose a time on the review screen (or wrote a date or
                    # clock time); the analysis reads only the text, so it may still list time.
                    "time_given": (row.get("time_period") not in (None, "unknown")
                                   or bool(row.get("incident_date")) or bool(row.get("incident_clock_time")))}
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None

    def issue_report_followups(self, report_id: UUID, country: str, region: str,
                               questions: list[dict], questions_en: list[dict]) -> bool:
        """Store round 1 (migration 022); False when it already exists or the report is withdrawn."""
        result = self._rpc("issue_report_followups", {
            **self._scope(report_id, country, region),
            "p_questions": questions, "p_questions_en": questions_en,
        })
        return bool(result.get("issued"))

    def _previous_analysis(self, scope: dict, country: str, region: str) -> dict | None:
        rows = self._db().table("report_analyses").select(
            "analysis_round,previous_state,incident_type,severity,red_flags"
        ).eq("report_id", scope["p_report_id"]).eq("country", country).eq("region", region).limit(1).execute().data
        if not rows:
            return None
        row = rows[0]
        if (row.get("analysis_round") or 1) < 2 or row.get("previous_state") != "completed" or not row.get("severity"):
            return None
        return {"incident_type": row["incident_type"], "severity": row["severity"],
                "red_flags": list(row.get("red_flags") or [])}

    def restore_report_analysis(
        self, report_id: UUID, country: str, region: str, generation_token: UUID,
    ) -> bool:
        """Put a re-run's previous completed result back; False when there is none."""
        result = self._rpc("restore_report_analysis", {
            **self._scope(report_id, country, region),
            "p_generation_token": str(generation_token),
        })
        return bool(result.get("restored"))

    def complete_report_analysis(
        self,
        report_id: UUID,
        country: str,
        region: str,
        generation_token: UUID,
        analysis,
        *,
        escalate: bool,
        priority: str | None,
        reason: str | None,
        prompt_version: str,
        model_id: str,
        severity_review_trace: list[dict[str, str]] | None = None,
    ):
        args = {
            **self._scope(report_id, country, region),
            "p_generation_token": str(generation_token),
            "p_incident_type": analysis.incident_type,
            "p_severity": analysis.severity,
            "p_confidence": float(analysis.confidence),
            "p_red_flags": list(analysis.red_flags),
            "p_missing_details": list(analysis.missing_details),
            "p_summary_en": analysis.summary_en,
            "p_prompt_version": prompt_version,
            "p_model_id": model_id,
            "p_escalate": escalate,
            "p_priority": priority,
            "p_reason": reason,
            "p_severity_review_trace": severity_review_trace or [],
        }
        return self._rpc("complete_report_analysis_with_trace", args)

    def save_report_analysis_references(
        self,
        report_id: UUID,
        country: str,
        region: str,
        generation_token: UUID,
        *,
        referral_categories: list[str],
        referral_resource_ids: list[str],
        legal_source_ids: list[str],
    ):
        return self._rpc("save_report_analysis_references", {
            **self._scope(report_id, country, region),
            "p_generation_token": str(generation_token),
            "p_referral_categories": list(dict.fromkeys(referral_categories)),
            "p_referral_resource_ids": list(dict.fromkeys(referral_resource_ids)),
            "p_legal_source_ids": list(dict.fromkeys(legal_source_ids)),
        })

    def fail_report_analysis(
        self, report_id: UUID, country: str, region: str, generation_token: UUID,
        priority: str = "standard",
    ):
        if priority not in ("high", "standard"):
            raise ReportRepositoryError("repository_invalid_input")
        args = {
            **self._scope(report_id, country, region),
            "p_generation_token": str(generation_token),
        }
        if priority == "high":
            try:
                return self._rpc(
                    "fail_report_analysis_with_priority",
                    {**args, "p_priority": priority},
                )
            except ReportRepositoryError as error:
                # Migration 016 may not be applied yet. A standard-priority
                # case is still better than no case, so fall back to it.
                if error.code != "repository_unavailable":
                    raise
        return self._rpc("fail_report_analysis", args)

    def mark_report_analysis_retryable(
        self, report_id: UUID, country: str, region: str, generation_token: UUID,
    ) -> bool:
        """Mark a just-failed analysis whose cause was temporary, so the sweep retries it (020)."""
        result = self._rpc("mark_report_analysis_retryable", {
            **self._scope(report_id, country, region),
            "p_generation_token": str(generation_token),
        })
        return bool(result.get("marked"))

    def record_report_agent_trace(
        self, report_id: UUID, country: str, region: str, generation_token: UUID, trace: ReportAgentTrace,
    ) -> bool:
        """Store the report graph's handoffs on the saved analysis (023). False when stale or withdrawn."""
        trace = ReportAgentTrace.model_validate(trace.model_dump())
        result = self._rpc("record_report_agent_trace", {
            **self._scope(report_id, country, region),
            "p_generation_token": str(generation_token),
            "p_trace": trace.model_dump(mode="json"),
        })
        return result.get("recorded") is True

    def retry_report_analysis(self, report_id: UUID, country: str, region: str) -> bool:
        """Put a retryable failure back to pending with a new token; False when not allowed."""
        result = self._rpc("retry_report_analysis", self._scope(report_id, country, region))
        return bool(result.get("retried"))

    def find_retryable_failed_analyses(
        self, *, retry_after_seconds: int = 300, limit: int = 100,
    ) -> list[StaleAnalysisReference]:
        """Failures marked retryable, with retries left, still received, failed at least 5 minutes ago."""
        if (type(retry_after_seconds) is not int or retry_after_seconds < 60
                or type(limit) is not int or not 1 <= limit <= 1000):
            raise ReportRepositoryError("repository_invalid_input")
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=retry_after_seconds)).isoformat()
        try:
            rows = self._db().table("report_analyses").select(
                "report_id,country,region,reports!inner(status)"
            ).eq("state", "failed").eq("retryable", True).lt("attempts", 2).eq(
                "reports.status", "received"
            ).lte("updated_at", cutoff).order("updated_at").limit(limit).execute().data
            if not isinstance(rows, list):
                raise ValueError
            return [StaleAnalysisReference.model_validate(
                {key: row[key] for key in ("report_id", "country", "region")}
            ) for row in rows]
        except ReportRepositoryError:
            raise
        except Exception:
            # Includes a database without migration 020 (no retryable column).
            raise ReportRepositoryError("repository_unavailable") from None

    def find_stale_pending_analyses(
        self, *, stale_after_seconds: int = 300, limit: int = 100,
    ) -> list[StaleAnalysisReference]:
        if type(stale_after_seconds) is not int or stale_after_seconds < 300 or type(limit) is not int or not 1 <= limit <= 1000:
            raise ReportRepositoryError("repository_invalid_input")
        cutoff = (datetime.now(timezone.utc) - timedelta(seconds=stale_after_seconds)).isoformat()
        try:
            # Only reports still received: a withdrawn report's pending row would
            # be skipped by the job anyway, and must not take one of the batch's
            # slots from a genuinely stuck analysis.
            rows = self._db().table("report_analyses").select(
                "report_id,country,region,reports!inner(status)"
            ).eq("state", "pending").eq("reports.status", "received").lte("created_at", cutoff).order(
                "created_at"
            ).limit(limit).execute().data
            if not isinstance(rows, list):
                raise ValueError
            return [StaleAnalysisReference.model_validate(
                {key: row[key] for key in ("report_id", "country", "region")}
            ) for row in rows]
        except ReportRepositoryError:
            raise
        except Exception:
            raise ReportRepositoryError("repository_unavailable") from None
