"""Reporting contract only: no persistence, redaction, providers or endpoint wiring.

Config membership, ownership, safe content, coarsening and idempotency require
service/database checks later. Never send ValidationError.errors() input/context
to a client or logger. hide_input_in_errors protects rendered errors only.
"""

from datetime import date as CalendarDate, datetime, timedelta
import re
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, SecretStr,
    StringConstraints, model_serializer, model_validator,
)


class ReportingModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


def _uuid(value):
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        raise ValueError("UUID required")
    try:
        parsed = UUID(value)
    except ValueError:
        raise ValueError("UUID required") from None
    if str(parsed) != value:
        raise ValueError("canonical UUID required")
    return parsed


def _utc(value):
    if isinstance(value, str):
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|\+00:00)", value):
            raise ValueError("UTC timestamp required")
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError("UTC timestamp required") from None
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("UTC timestamp required")
    return value


def _date(value):
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return CalendarDate.fromisoformat(value)
        except ValueError:
            pass
    if type(value) is CalendarDate:
        return value
    raise ValueError("calendar date required")


def _text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("NUL is not permitted")
    return value


def _private_text(value: SecretStr) -> SecretStr:
    text = value.get_secret_value().strip()
    if not 1 <= len(text) <= 2000 or "\x00" in text:
        raise ValueError("text must contain 1 to 2000 characters without NUL")
    return SecretStr(text)


def _integer(value):
    if type(value) is not int:
        raise ValueError("integer required")
    return value


def _true(value):
    if value is not True:
        raise ValueError("true required")
    return value


def _zone(value: str) -> str:
    # Shape only: allowed IANA identifiers must come from future country config.
    # Do not depend on an OS timezone database (not available on all Windows hosts).
    if not re.fullmatch(r"(?:UTC|[A-Za-z_+-]+(?:/[A-Za-z0-9_+-]+)+)", value):
        raise ValueError("IANA timezone identifier required")
    return value


def _json_bytes(value: BaseModel | dict | list) -> int:
    """Match PostgreSQL's 8192-byte JSONB guards, using the wire JSON form."""
    import json

    def normalize(item):
        if isinstance(item, BaseModel):
            return item.model_dump(mode="json", exclude_none=True)
        if isinstance(item, list):
            return [normalize(member) for member in item]
        if isinstance(item, dict):
            return {key: normalize(member) for key, member in item.items()}
        return item

    data = normalize(value)
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8"))


Id = Annotated[UUID, BeforeValidator(_uuid)]
UtcTimestamp = Annotated[datetime, BeforeValidator(_utc)]
ReportDate = Annotated[CalendarDate, BeforeValidator(_date)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
ReportText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000), AfterValidator(_text)]
PrivateText = Annotated[SecretStr, AfterValidator(_private_text)]
Revision = Annotated[int, Field(ge=1, le=2147483647)]
Round = Annotated[int, Field(ge=1, le=2)]
Latitude = Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
Cursor = Annotated[str, StringConstraints(min_length=1, max_length=256)]
ReferenceCode = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9-]{8,32}$")]
ReportLanguage = Literal["si", "ta", "en", "si_en", "ta_en", "unknown"]
LanguageSource = Literal["detected", "user"]
VoiceLanguage = Literal["si", "ta", "en"]
ConsentChoice = Literal["anonymous", "share_identity"]
InputMethod = Literal["text", "voice"]
Subject = Literal["me", "someone_else"]
TranslationStatus = Literal["translated", "not_required"]
FollowupStatus = Literal["pending", "ready", "unavailable", "complete"]


class ReportScope(ReportingModel):
    country: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}$")]
    region: ShortText


class LanguageClassification(ReportingModel):
    language: ReportLanguage
    language_source: Literal["detected"] = "detected"


class ReportTime(ReportingModel):
    period: Literal["morning", "afternoon", "evening", "night", "late_night", "unknown"] = "unknown"
    date: ReportDate | None = None
    clock_time: Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")] | None = None
    timezone: Annotated[str, StringConstraints(min_length=1, max_length=64), AfterValidator(_zone)] | None = None

    @model_validator(mode="after")
    def clock_requires_timezone(self):
        if self.clock_time is not None and self.timezone is None:
            raise ValueError("clock time requires timezone")
        return self


class DistrictLocation(ReportingModel):
    kind: Literal["district"]
    district_id: ShortText


class TransientCoordinates(ReportingModel):
    """Only prepare accepts these; never serialize or persist raw coordinates."""
    kind: Literal["coordinates"]
    latitude: Latitude
    longitude: Longitude

    @model_serializer
    def _safe_serialization(self) -> dict[str, str]:
        """Prevent accidental model serialization from emitting raw GPS input."""
        return {"kind": self.kind}

    def __repr_args__(self):
        # Defensive only: request logging is separately prohibited.
        return [("kind", self.kind)]


class CoarseLocation(ReportingModel):
    """Server output only. A future coarsening tool must verify the grid."""
    kind: Literal["coarse_point"]
    grid_id: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    centroid_latitude: Latitude
    centroid_longitude: Longitude
    resolution_m: Annotated[Literal[1000], BeforeValidator(_integer)] = 1000


PrepareLocation = Annotated[DistrictLocation | TransientCoordinates, Field(discriminator="kind")]
StoredLocation = Annotated[DistrictLocation | CoarseLocation, Field(discriminator="kind")]
LocationKind = Literal["district", "coarse_point"]


def _check_location_kind(record):
    expected = record.location.kind if record.location is not None else None
    if record.location_kind != expected:
        raise ValueError("location_kind must match location or both must be absent")
    return record


class TranscriptionMetadata(ReportScope):
    draft_id: Id
    operation_id: Id
    encoding: Literal["LINEAR16"]
    sample_rate_hz: Annotated[int, Field(ge=8000, le=48000)]
    channels: Annotated[Literal[1], BeforeValidator(_integer)]
    voice_language: VoiceLanguage
    voice_language_is_explicit: bool = False


class TranscriptionSegment(ReportingModel):
    start_offset: Annotated[int, Field(ge=0, le=2000)]
    end_offset: Annotated[int, Field(ge=0, le=2000)]
    start_ms: Annotated[int, Field(ge=0, le=55000)] | None = None
    end_ms: Annotated[int, Field(ge=0, le=55000)] | None = None
    avg_logprob: Annotated[float, Field(allow_inf_nan=False)] | None
    no_speech_prob: Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)] | None
    needs_review: bool

    @model_validator(mode="after")
    def ordered(self):
        if self.start_offset > self.end_offset:
            raise ValueError("segment offsets must be ordered")
        if (self.start_ms is None) != (self.end_ms is None):
            raise ValueError("segment timing requires both bounds")
        if self.start_ms is not None and self.start_ms > self.end_ms:
            raise ValueError("segment timing must be ordered")
        if (self.avg_logprob is None or self.no_speech_prob is None) and not self.needs_review:
            raise ValueError("missing metrics require review")
        return self


class TranscriptionResponse(ReportingModel):
    transcription_id: Id
    draft_id: Id
    effective_voice_language: VoiceLanguage
    recognition_language: VoiceLanguage | None
    transcript: ReportText = Field(repr=False)
    segments: Annotated[list[TranscriptionSegment], Field(max_length=2000)]
    review_required: Annotated[Literal[True], BeforeValidator(_true)]

    @model_validator(mode="after")
    def segment_bounds(self):
        previous_offset = previous_ms = 0
        for segment in self.segments:
            if segment.start_offset < previous_offset or segment.end_offset > len(self.transcript):
                raise ValueError("segment outside transcript or out of order")
            previous_offset = segment.end_offset
            if segment.start_ms is not None:
                if segment.start_ms < previous_ms:
                    raise ValueError("segment timing out of order")
                previous_ms = segment.end_ms
        return self


class PrepareReportRequest(ReportScope):
    draft_id: Id
    operation_id: Id
    source_revision: Revision
    input_method: InputMethod
    # SecretStr masks accidental serialisation. The route also deletes its raw
    # local reference before provider/database work begins.
    confirmed_text: PrivateText
    transcription_id: Id | None = None
    location: PrepareLocation | None = None

    @model_serializer(mode="wrap")
    def _safe_serialization(self, handler):
        """Keep the raw submission text out of accidental model dumps."""
        serialized = handler(self)
        serialized.pop("confirmed_text", None)
        return serialized

    @model_validator(mode="after")
    def voice_context(self):
        if (self.input_method == "voice") != (self.transcription_id is not None):
            raise ValueError("transcription context required only for voice")
        if self.input_method == "text" and "transcription_id" in self.model_fields_set:
            raise ValueError("text cannot supply transcription context")
        return self


class PreparedText(ReportingModel):
    redacted_source_text: ReportText = Field(repr=False)
    english_text: ReportText = Field(repr=False)
    language: ReportLanguage
    language_source: LanguageSource
    translation_status: TranslationStatus

    @model_validator(mode="after")
    def english_copy(self):
        # 004 treats not_required as an identical-text state, without requiring
        # language=en. Keep the deployed SQL's source-of-truth semantics.
        if self.translation_status == "not_required" and self.redacted_source_text != self.english_text:
            raise ValueError("not_required requires identical source and English text")
        return self


StreetLighting = Literal["working", "dim", "off_or_broken", "no_streetlights"]
KnownTimePeriod = Literal["morning", "afternoon", "evening", "night", "late_night"]


class ReportContextAssessment(ReportingModel):
    status: Literal["assessed", "unavailable"] = "unavailable"
    clock_time: Annotated[str, StringConstraints(pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")] | None = None
    period: KnownTimePeriod | None = None
    street_lighting: StreetLighting | None = None

    @model_validator(mode="after")
    def valid_assessment(self):
        if self.status == "unavailable" and any((self.clock_time, self.period, self.street_lighting)):
            raise ValueError("unavailable_context_has_findings")
        if self.clock_time:
            hour = int(self.clock_time[:2])
            period = ("late_night" if hour < 5 else "morning" if hour < 12 else
                      "afternoon" if hour < 17 else "evening" if hour < 21 else "night")
            if self.period != period:
                raise ValueError("clock_period_mismatch")
        return self


class PreparationResponse(PreparedText, ReportScope):
    preparation_id: Id
    draft_id: Id
    source_revision: Revision
    status: Literal["ready"]
    created_at: UtcTimestamp
    expires_at: UtcTimestamp
    location_kind: LocationKind | None = None
    location: StoredLocation | None = None
    integrity_context: ReportContextAssessment | None = None

    @model_validator(mode="after")
    def expiry_order(self):
        if self.expires_at <= self.created_at:
            raise ValueError("expiry must follow creation")
        return _check_location_kind(self)


class ConsentUpdateRequest(ReportingModel):
    choice: ConsentChoice
    consent_notice_version: ShortText
    notice_locale: VoiceLanguage


class ConsentChangeRequest(ReportingModel):
    share_identity: bool
    notice_version: ShortText
    notice_locale: VoiceLanguage


class ConsentDecision(ConsentUpdateRequest):
    decided_at: UtcTimestamp


class CreateReportRequest(ReportScope):
    preparation_id: Id
    source_revision: Revision
    subject: Subject
    time: ReportTime | None = None
    consent_notice_version: ShortText
    notice_locale: VoiceLanguage
    identity_sharing: ConsentChoice = "anonymous"
    street_lighting: StreetLighting | None = None


class ReportReceipt(PreparedText, ReportScope):
    report_id: Id
    reference_code: ReferenceCode
    status: Literal["received", "withdrawn"]
    received_at: UtcTimestamp
    source_revision: Revision
    input_method: InputMethod
    subject: Subject
    time: ReportTime | None = None
    location_kind: LocationKind | None = None
    location: StoredLocation | None = None
    consent: ConsentDecision

    @model_validator(mode="after")
    def consistent_location_kind(self):
        return _check_location_kind(self)


class ReportHistoryRequest(ReportingModel):
    cursor: Cursor | None = None
    limit: Annotated[int, Field(ge=1, le=50, strict=True)] = 20


class ReportHistoryItem(ReportScope):
    report_id: Id
    reference_code: ReferenceCode
    received_at: UtcTimestamp
    status: Literal["received", "escalated", "in_review", "info_requested", "confirmed", "dismissed", "withdrawn"]
    severity: Literal["low", "medium", "high"] | None = None
    redacted_source_text: ReportText = Field(repr=False)
    analysis_state: Literal["pending", "completed", "failed"] | None = None
    integrity_state: Literal["pending", "processing", "completed", "partial", "blocked", "failed", "cancelled"] | None = None
    integrity_status: Literal["under_review", "needs_more_information", "possible_duplicate"] | None = None


class ReportHistoryResponse(ReportingModel):
    items: Annotated[list[ReportHistoryItem], Field(max_length=50)]
    next_cursor: Cursor | None = None


class TapDetailsRequest(ReportingModel):
    lighting: Literal["daylight", "well_lit", "dim", "dark", "unknown", "prefer_not_to_say"] | None = None
    crowd: Literal["crowded", "some_people", "quiet", "alone", "unknown", "prefer_not_to_say"] | None = None
    setting: Literal["street", "public_transport", "stop_or_station", "workplace_or_education", "indoor_public_place", "other", "unknown", "prefer_not_to_say"] | None = None
    transport: Literal["walking", "bus", "train", "three_wheeler", "taxi_or_ride_hail", "private_vehicle", "none", "other", "unknown", "prefer_not_to_say"] | None = None

    @model_validator(mode="after")
    def nonempty(self):
        if not any(getattr(self, key) is not None for key in type(self).model_fields):
            raise ValueError("at least one tap answer required")
        return self


class FollowupOption(ReportingModel):
    option_id: ShortText
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class FollowupQuestion(ReportingModel):
    question_id: Id
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    language: VoiceLanguage
    answer_type: Literal["text", "single_choice"]
    options: Annotated[list[FollowupOption], Field(min_length=2, max_length=8)] | None = None
    skippable: Annotated[Literal[True], BeforeValidator(_true)]

    @model_validator(mode="after")
    def choice_options(self):
        if (self.answer_type == "single_choice") != (self.options is not None):
            raise ValueError("options required only for single_choice")
        if self.options and len({item.option_id for item in self.options}) != len(self.options):
            raise ValueError("option IDs must be unique")
        if _json_bytes(self) > 8192:
            raise ValueError("question exceeds the database JSON byte limit")
        return self


class FollowupSummary(ReportingModel):
    state: FollowupStatus
    rounds_used: Annotated[int, Field(ge=0, le=2)]


class FollowupState(FollowupSummary):
    report_id: Id
    round: Round | None = None
    question_set_id: Id | None = None
    questions: Annotated[list[FollowupQuestion], Field(max_length=3)]
    retry_after_seconds: Annotated[int, Field(ge=1, le=300)] | None = None

    @model_validator(mode="after")
    def ready_questions(self):
        if self.state == "ready":
            if not self.questions or self.round is None or self.question_set_id is None:
                raise ValueError("ready requires issued questions and round")
            if self.round != self.rounds_used + 1:
                raise ValueError("ready round must follow consumed rounds")
        elif self.questions or self.round is not None or self.question_set_id is not None:
            raise ValueError("only ready exposes an active question set")
        if len({q.question_id for q in self.questions}) != len(self.questions):
            raise ValueError("question IDs must be unique")
        if _json_bytes(self.questions) > 8192:
            raise ValueError("question set exceeds the database JSON byte limit")
        return self


class FollowupAnswer(ReportingModel):
    question_id: Id
    text: PrivateText | None = Field(default=None, repr=False, exclude=True)
    option_id: ShortText | None = None

    @model_validator(mode="after")
    def one_answer(self):
        if (self.text is None) == (self.option_id is None):
            raise ValueError("exactly one answer type required")
        return self


class FollowupAnswerRequest(ReportingModel):
    question_set_id: Id
    round: Round
    skip_round: bool = False
    answers: Annotated[list[FollowupAnswer], Field(max_length=3)]

    @model_validator(mode="after")
    def bounded_answers(self):
        if self.skip_round == bool(self.answers):
            raise ValueError("skip requires no answers; otherwise at least one is required")
        if len({a.question_id for a in self.answers}) != len(self.answers):
            raise ValueError("question IDs must be unique")
        if sum(len(a.text.get_secret_value()) for a in self.answers if a.text is not None) > 2000:
            raise ValueError("total answer text exceeds 2000 characters")
        return self


class StoredTextAnswer(PreparedText):
    question_id: Id


class StoredChoiceAnswer(ReportingModel):
    question_id: Id
    option_id: ShortText


class FollowupAnswersPayload(ReportingModel):
    round: Round
    answers: Annotated[list[StoredTextAnswer | StoredChoiceAnswer], Field(min_length=1, max_length=3)]

    @model_validator(mode="after")
    def unique_answers(self):
        if len({a.question_id for a in self.answers}) != len(self.answers):
            raise ValueError("question IDs must be unique")
        if _json_bytes(self) > 8192:
            raise ValueError("addition exceeds the database JSON byte limit")
        return self


class FollowupSkippedPayload(ReportingModel):
    question_set_id: Id
    round: Round

    @model_validator(mode="after")
    def byte_limit(self):
        if _json_bytes(self) > 8192:
            raise ValueError("addition exceeds the database JSON byte limit")
        return self


class AdditionBase(ReportScope):
    addition_id: Id
    report_id: Id
    created_at: UtcTimestamp
    status: Literal["ready"]


class TapDetailsAddition(AdditionBase):
    kind: Literal["tap_details"]
    payload: TapDetailsRequest


class FollowupAnswersAddition(AdditionBase):
    kind: Literal["followup_answers"]
    payload: FollowupAnswersPayload


class FollowupSkippedAddition(AdditionBase):
    kind: Literal["followup_skipped"]
    payload: FollowupSkippedPayload


ReportAddition = Annotated[TapDetailsAddition | FollowupAnswersAddition | FollowupSkippedAddition, Field(discriminator="kind")]


class ReportDetail(ReportingModel):
    receipt: ReportReceipt
    additions: Annotated[list[ReportAddition], Field(max_length=100)]
    next_cursor: Cursor | None = None
    followup: FollowupSummary


class ReportReadQuery(ReportingModel):
    cursor: Cursor | None = None
    limit: Annotated[int, Field(ge=1, le=100)] = 20


class IdempotencyHeaders(ReportingModel):
    """Header value contract, not request-body fields or FastAPI wiring."""
    idempotency_key: Id


class WithdrawalRequest(ReportingModel):
    pass


class WithdrawalReceipt(ReportingModel):
    report_id: Id
    reference_code: ReferenceCode
    status: Literal["withdrawn"]
    withdrawn_at: UtcTimestamp


ERROR_GROUPS = {
    "validation": "MALFORMED_REQUEST VALIDATION_FAILED AUDIO_TOO_LONG AUDIO_INVALID AUDIO_FORMAT_UNSUPPORTED NO_SPEECH TRANSCRIPT_TOO_LONG REDACTED_TEXT_EMPTY TRANSLATION_TOO_LONG COUNTRY_OR_REGION_INVALID DISTRICT_INVALID CONSENT_NOTICE_INVALID ANSWER_INVALID",
    "unauthorized": "AUTH_REQUIRED SESSION_INVALID",
    "forbidden": "TRAVELLER_REQUIRED",
    "notFound": "RESOURCE_NOT_FOUND",
    "conflict": "IDEMPOTENCY_CONFLICT OPERATION_IN_PROGRESS PREPARATION_STALE PREPARATION_CONSUMED SCOPE_MISMATCH REPORT_ALREADY_CREATED REPORT_WITHDRAWN FOLLOWUP_ROUND_CLOSED QUESTION_SET_STALE CONSENT_NOTICE_CHANGED TRANSCRIPTION_IN_PROGRESS TRANSCRIPTION_ALREADY_USED",
    "expired": "PREPARATION_EXPIRED TRANSCRIPTION_RESULT_UNAVAILABLE",
    "tooLarge": "AUDIO_TOO_LARGE REQUEST_TOO_LARGE",
    "rateLimited": "TRANSCRIPTION_RATE_LIMITED",
    "audioFormat": "AUDIO_FORMAT_UNSUPPORTED",
    "rateLimit": "RATE_LIMITED",
    "generic": "INTERNAL_ERROR",
    "processingFailed": "TRANSCRIPTION_FAILED TRANSLATION_FAILED TRANSLATION_INVALID NAME_REDACTION_FAILED NAME_REDACTION_INVALID",
    "unavailable": "PROCESSING_UNAVAILABLE STORAGE_UNAVAILABLE PRIVACY_CONFIGURATION_UNAVAILABLE",
    "tryAgain": "PREPARE_TIMEOUT ADDITION_PROCESSING_TIMEOUT",
    "processingTimeout": "PROCESSING_TIMEOUT",
}
ERROR_MESSAGE_KEYS = {
    code: f"reporting.errors.{group}"
    for group, codes in ERROR_GROUPS.items() for code in codes.split()
}
ReportErrorCode = Literal[tuple(ERROR_MESSAGE_KEYS)]
ReportMessageKey = Literal[tuple(sorted(set(ERROR_MESSAGE_KEYS.values())))]
FieldPath = Annotated[str, StringConstraints(pattern=r"^[a-z_]+(?:\.(?:[a-z_]+|[0-9]+))*$", max_length=128)]


class ReportError(ReportingModel):
    code: ReportErrorCode
    message_key: ReportMessageKey
    retryable: bool
    retry_after_seconds: Annotated[int, Field(ge=1, le=3600)] | None = None
    field_paths: Annotated[list[FieldPath], Field(max_length=32)] | None = None

    @model_validator(mode="after")
    def message_matches_code(self):
        if self.message_key != ERROR_MESSAGE_KEYS[self.code]:
            raise ValueError("message key must match code")
        return self


class ReportErrorEnvelope(ReportingModel):
    error: ReportError
