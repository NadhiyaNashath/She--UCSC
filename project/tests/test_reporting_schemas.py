"""Contract fixtures only; no endpoints, database, provider or real report data."""

import json
from pathlib import Path
import re

import pytest
from pydantic import TypeAdapter, ValidationError

from app.shared.schemas import reporting as s

ID = "00000000-0000-4000-8000-000000000001"
ID2 = "00000000-0000-4000-8000-000000000002"
TEXT = "[REDACTED] Fictional description."
SCOPE = {"country": "lk", "region": "lk"}
UTC = "2026-11-25T10:00:00Z"
PREPARE = dict(SCOPE, draft_id=ID, operation_id=ID2, source_revision=1,
               input_method="text", confirmed_text=TEXT)
CREATE = dict(SCOPE, preparation_id=ID, source_revision=1, subject="me",
              consent_notice_version="v1", notice_locale="en")
PREPARED_TEXT = dict(redacted_source_text=TEXT, english_text=TEXT, language="en",
                     language_source="detected", translation_status="not_required")
PREPARED = dict(SCOPE, **PREPARED_TEXT, preparation_id=ID, draft_id=ID2,
                source_revision=1, status="ready", created_at=UTC,
                expires_at="2026-11-26T10:00:00Z")
CONSENT = dict(choice="anonymous", consent_notice_version="v1",
               notice_locale="en", decided_at=UTC)
RECEIPT = dict(SCOPE, **PREPARED_TEXT, report_id=ID, reference_code="FIXTURE-001",
               status="received", received_at=UTC, source_revision=1,
               input_method="text", subject="me", consent=CONSENT)
QUESTION = dict(question_id=ID, prompt="Fictional context question?", language="en",
                answer_type="text", skippable=True)
METADATA = dict(SCOPE, draft_id=ID, operation_id=ID2, encoding="LINEAR16",
                sample_rate_hz=16000, channels=1, voice_language="ta")


def test_document_examples_validate_against_schemas():
    document = (Path(__file__).parents[1] / "docs/reporting-contract.md").read_text(encoding="utf-8")
    examples = re.findall(r"```json\s*(.*?)\s*```", document, re.S)
    schemas = [s.PrepareReportRequest, s.PreparationResponse, s.CreateReportRequest,
               s.TapDetailsRequest, s.FollowupAnswerRequest, s.ConsentUpdateRequest,
               s.TranscriptionMetadata]
    assert len(examples) == len(schemas) == 7
    for example, schema in zip(examples, schemas, strict=True):
        schema.model_validate(json.loads(example))
        schema.model_validate_json(example)


@pytest.mark.parametrize("field", [
    "user_id", "owner_hash", "latitude", "longitude", "raw_coordinates", "location",
    "language_hint", "language", "language_source", "voice_language", "text", "email", "location_kind",
])
def test_create_rejects_identity_coordinates_language_and_extra_fields(field):
    with pytest.raises(ValidationError):
        s.CreateReportRequest.model_validate(dict(CREATE, **{field: "fixture"}))


@pytest.mark.parametrize("model,payload", [
    (s.PrepareReportRequest, PREPARE), (s.PreparationResponse, PREPARED),
    (s.ReportReceipt, RECEIPT), (s.TranscriptionMetadata, METADATA),
    (s.TapDetailsRequest, {"lighting": "unknown"}),
    (s.ConsentUpdateRequest, {k: v for k, v in CONSENT.items() if k != "decided_at"}),
    (s.FollowupQuestion, QUESTION), (s.WithdrawalRequest, {}),
])
def test_objects_reject_extra_fields(model, payload):
    with pytest.raises(ValidationError):
        model.model_validate(dict(payload, user_id=ID))


@pytest.mark.parametrize("key", ["language_hint", "language", "language_source", "user_id"])
def test_prepare_rejects_client_classification_and_identity(key):
    with pytest.raises(ValidationError):
        s.PrepareReportRequest.model_validate(dict(PREPARE, **{key: "en"}))


def test_recursive_extra_fields_rejected():
    with pytest.raises(ValidationError):
        s.CreateReportRequest.model_validate(dict(CREATE, time={"user_id": ID}))
    with pytest.raises(ValidationError):
        s.ReportReceipt.model_validate(dict(RECEIPT, consent=dict(CONSENT, email="fixture")))
    with pytest.raises(ValidationError):
        s.ReportReceipt.model_validate(dict(RECEIPT, location={"kind": "coordinates", "latitude": 0, "longitude": 0}))


@pytest.mark.parametrize("value", ["x", "x" * 2000, "\u0d85" * 2000, "  [REDACTED]  "])
def test_text_boundary_and_unicode_codepoints(value):
    parsed = s.PrepareReportRequest.model_validate(dict(PREPARE, confirmed_text=value))
    assert parsed.confirmed_text.get_secret_value() == value.strip()


@pytest.mark.parametrize("value", ["", "  ", "x" * 2001, "\u0ba4" * 2001, "[REDACTED]\x00"])
def test_confirmed_text_rejects_empty_long_and_nul(value):
    with pytest.raises(ValidationError):
        s.PrepareReportRequest.model_validate(dict(PREPARE, confirmed_text=value))


@pytest.mark.parametrize("model,payload,field", [
    (s.PreparationResponse, PREPARED, "redacted_source_text"),
    (s.PreparationResponse, PREPARED, "english_text"),
    (s.ReportReceipt, RECEIPT, "redacted_source_text"),
    (s.FollowupAnswer, {"question_id": ID, "text": TEXT}, "text"),
])
def test_all_content_text_limits(model, payload, field):
    with pytest.raises(ValidationError):
        model.model_validate(dict(payload, **{field: "x" * 2001}))


def test_sensitive_transient_inputs_hidden_from_repr_and_dump():
    request = s.PrepareReportRequest.model_validate(PREPARE)
    assert TEXT not in repr(request)
    assert "confirmed_text" not in request.model_dump()
    assert "confirmed_text" not in request.model_dump_json()
    answer = s.FollowupAnswer(question_id=ID, text=TEXT)
    assert TEXT not in repr(answer)
    assert "text" not in answer.model_dump()
    with pytest.raises(ValidationError) as error:
        s.PrepareReportRequest.model_validate(dict(PREPARE, confirmed_text=TEXT * 100))
    assert TEXT not in str(error.value)


def test_voice_context_required_only_for_voice():
    s.PrepareReportRequest.model_validate(dict(PREPARE, input_method="voice", transcription_id=ID))
    for updates in ({"input_method": "voice"}, {"transcription_id": ID}, {"transcription_id": None}):
        with pytest.raises(ValidationError):
            s.PrepareReportRequest.model_validate(dict(PREPARE, **updates))


@pytest.mark.parametrize("updates", [{"source_revision": True}, {"source_revision": "1"},
                                       {"source_revision": 0}, {"source_revision": 2147483648}])
def test_strict_revision(updates):
    with pytest.raises(ValidationError):
        s.PrepareReportRequest.model_validate(dict(PREPARE, **updates))


@pytest.mark.parametrize("updates", [{"sample_rate_hz": True}, {"sample_rate_hz": 7999},
                                       {"sample_rate_hz": 48001}, {"channels": True},
                                       {"voice_language": "unknown"}, {"voice_language_is_explicit": 1}])
def test_transcription_metadata_limits(updates):
    with pytest.raises(ValidationError):
        s.TranscriptionMetadata.model_validate(dict(METADATA, **updates))


def test_prepare_only_transient_coordinates_are_finite_bounded_and_hidden():
    location = {"kind": "coordinates", "latitude": 0.0, "longitude": 0.0}
    parsed = s.PrepareReportRequest.model_validate(dict(PREPARE, location=location))
    assert "latitude" not in parsed.model_dump()["location"]
    for key, value in [("latitude", 91), ("longitude", -181), ("latitude", float("nan")),
                       ("longitude", float("inf")), ("latitude", True)]:
        with pytest.raises(ValidationError):
            s.PrepareReportRequest.model_validate(dict(PREPARE, location=dict(location, **{key: value})))
    with pytest.raises(ValidationError):
        s.PrepareReportRequest.model_validate(dict(PREPARE, location=dict(location, district_id="fixture")))
    with pytest.raises(ValidationError):
        s.ReportReceipt.model_validate(dict(RECEIPT, location=location))


@pytest.mark.parametrize("model,payload", [(s.PreparationResponse, PREPARED), (s.ReportReceipt, RECEIPT)])
def test_stored_location_kind_agrees_with_location(model, payload):
    point = dict(kind="coarse_point", grid_id="schema-fixture-cell",
                 centroid_latitude=0.0045, centroid_longitude=0.0045, resolution_m=1000)
    district = dict(kind="district", district_id="fixture-district")
    for location in (point, district):
        result = model.model_validate(dict(payload, location=location, location_kind=location["kind"]))
        if result.location_kind != result.location.kind:
            raise AssertionError("location_discriminator_mismatch")
        with pytest.raises(ValidationError):
            model.model_validate(dict(payload, location=location))
        other_kind = "district" if location["kind"] == "coarse_point" else "coarse_point"
        with pytest.raises(ValidationError):
            model.model_validate(dict(payload, location=location, location_kind=other_kind))
        with pytest.raises(ValidationError):
            model.model_validate(dict(payload, location=location, location_kind=None))
    model.model_validate(dict(payload, location=None, location_kind=None))
    for kind in ("district", "coarse_point"):
        with pytest.raises(ValidationError):
            model.model_validate(dict(payload, location_kind=kind))
    # Deliberate legacy-literal rejection fixture, not a supported alias.
    for updates in (
        dict(location=dict(point, kind="coarse"), location_kind="coarse_point"),
        dict(location=point, location_kind="coarse"),
        dict(location=dict(district, centroid_latitude=0.0045), location_kind="district"),
        dict(location=dict(point, district_id="fixture-district"), location_kind="coarse_point"),
    ):
        with pytest.raises(ValidationError):
            model.model_validate(dict(payload, **updates))


def test_stored_location_json_schema_exposes_only_new_discriminator():
    schema = TypeAdapter(s.StoredLocation).json_schema()
    if set(schema["discriminator"]["mapping"]) != {"district", "coarse_point"}:
        raise AssertionError("unexpected_stored_location_tags")


def test_time_precision_and_calendar_validation():
    s.ReportTime(date="2026-11-24")
    s.ReportTime(clock_time="12:05", timezone="Asia/Colombo")
    s.ReportTime()
    for time in ({"date": "2026-02-30"}, {"clock_time": "12:05"},
                 {"clock_time": "24:00", "timezone": "Asia/Colombo"},
                 {"timezone": "../fixture"}, {"timezone": "local time"}, {"date": ""}):
        with pytest.raises(ValidationError):
            s.ReportTime.model_validate(time)


def test_ready_only_preparation_and_utc_expiry():
    s.PreparationResponse.model_validate(PREPARED)
    for updates in ({"status": "pending"}, {"expires_at": UTC},
                    {"created_at": "2026-11-25T10:00:00"},
                    {"created_at": "2026-11-25T10:00:00+05:30"},
                    {"english_text": "Different fixture"}):
        with pytest.raises(ValidationError):
            s.PreparationResponse.model_validate(dict(PREPARED, **updates))
    s.PreparationResponse.model_validate(dict(PREPARED, language="unknown", translation_status="translated"))
    s.PreparationResponse.model_validate(dict(PREPARED, language="unknown", translation_status="not_required"))


def test_transcription_segment_review_and_offsets():
    segment = dict(start_offset=0, end_offset=len(TEXT), avg_logprob=None,
                   no_speech_prob=None, needs_review=True)
    response = dict(transcription_id=ID, draft_id=ID2, effective_voice_language="si",
                    recognition_language=None, transcript=TEXT, segments=[segment], review_required=True)
    s.TranscriptionResponse.model_validate(response)
    for updates in ({"end_offset": 2000}, {"needs_review": False},
                    {"avg_logprob": float("nan")}, {"no_speech_prob": 1.1},
                    {"start_ms": 55001, "end_ms": 55001}, {"start_ms": 10}):
        with pytest.raises(ValidationError):
            s.TranscriptionResponse.model_validate(dict(response, segments=[dict(segment, **updates)]))
    for updates in ({"review_required": 1}, {"transcript": "x" * 2001},
                    {"segments": [segment, segment]}, {"confidence": 0.9}):
        with pytest.raises(ValidationError):
            s.TranscriptionResponse.model_validate(dict(response, **updates))


def test_tap_details_need_at_least_one_real_answer():
    s.TapDetailsRequest(lighting="unknown")
    for payload in ({}, {"crowd": None}, {"crowd": "unsupported"}):
        with pytest.raises(ValidationError):
            s.TapDetailsRequest.model_validate(payload)


def test_followup_question_types_bounds_and_ready_state():
    s.FollowupQuestion.model_validate(QUESTION)
    state = dict(report_id=ID, state="ready", rounds_used=0, round=1,
                 question_set_id=ID2, questions=[QUESTION])
    s.FollowupState.model_validate(state)
    for updates in ({"questions": []}, {"questions": [QUESTION, QUESTION]},
                    {"round": 3}, {"rounds_used": 2}, {"state": "complete"}):
        with pytest.raises(ValidationError):
            s.FollowupState.model_validate(dict(state, **updates))
    for updates in ({"skippable": False}, {"skippable": 1}, {"prompt": "x" * 501},
                    {"answer_type": "single_choice"}, {"options": []}):
        with pytest.raises(ValidationError):
            s.FollowupQuestion.model_validate(dict(QUESTION, **updates))
    options = [{"option_id": "one", "label": "Fixture one"}, {"option_id": "two", "label": "Fixture two"}]
    s.FollowupQuestion.model_validate(dict(QUESTION, answer_type="single_choice", options=options))
    with pytest.raises(ValidationError):
        s.FollowupQuestion.model_validate(dict(QUESTION, answer_type="single_choice", options=[options[0]] * 2))


def test_followup_answer_xor_total_length_duplicates_and_skip():
    request = dict(question_set_id=ID, round=1, answers=[{"question_id": ID, "text": TEXT}])
    s.FollowupAnswerRequest.model_validate(request)
    s.FollowupAnswerRequest(question_set_id=ID, round=2, skip_round=True, answers=[])
    invalid_answers = [[], [{"question_id": ID}],
                       [{"question_id": ID, "text": TEXT, "option_id": "one"}],
                       [{"question_id": ID, "option_id": "one"}] * 2,
                       [{"question_id": ID, "text": "x" * 1001}, {"question_id": ID2, "text": "x" * 1000}]]
    for answers in invalid_answers:
        with pytest.raises(ValidationError):
            s.FollowupAnswerRequest.model_validate(dict(request, answers=answers))
    with pytest.raises(ValidationError):
        s.FollowupAnswerRequest.model_validate(dict(request, skip_round=True))


def test_addition_payloads_and_report_detail_are_identity_free():
    base = dict(SCOPE, addition_id=ID2, report_id=ID, created_at=UTC, status="ready")
    additions = [
        dict(base, kind="tap_details", payload={"lighting": "unknown"}),
        dict(base, kind="followup_answers", payload={"round": 1,
             "answers": [dict(PREPARED_TEXT, question_id=ID)]}),
        dict(base, kind="followup_skipped", payload={"question_set_id": ID, "round": 2}),
    ]
    adapter = TypeAdapter(s.ReportAddition)
    for addition in additions:
        adapter.validate_python(addition)
    s.ReportDetail(receipt=RECEIPT, additions=additions, followup={"state": "complete", "rounds_used": 2})
    with pytest.raises(ValidationError):
        adapter.validate_python(dict(base, kind="followup_answers", payload={
            "round": 1, "answers": [{"question_id": ID, "text": TEXT}]}))


def test_database_source_of_truth_for_identical_not_required_text():
    s.PreparedText(redacted_source_text=TEXT, english_text=TEXT, language="unknown",
                   language_source="detected", translation_status="not_required")


def test_database_json_byte_caps_are_enforced():
    # Each Sinhala code point takes three UTF-8 bytes; the cap is bytes, not characters.
    large = "\u0d85" * 3000
    with pytest.raises(ValidationError):
        s.FollowupQuestion.model_validate(dict(QUESTION, prompt=large))
    with pytest.raises(ValidationError):
        s.FollowupAnswersPayload.model_validate({"round": 1, "answers": [{
            "question_id": ID, "redacted_source_text": large[:2000], "english_text": large[:2000],
            "language": "si", "language_source": "detected", "translation_status": "translated",
        }]})
    options = [{"option_id": f"option-{index}", "label": "\u0d85" * 120} for index in range(8)]
    questions = [dict(QUESTION, question_id=f"00000000-0000-4000-8000-0000000000{index + 1:02d}",
                      prompt="\u0d85" * 500, answer_type="single_choice", options=options) for index in range(3)]
    with pytest.raises(ValidationError):
        s.FollowupState.model_validate({"report_id": ID, "state": "ready", "rounds_used": 0,
                                        "round": 1, "question_set_id": ID2, "questions": questions})


def test_timezone_matches_database_64_character_limit():
    s.ReportTime(clock_time="12:05", timezone="A/" + "b" * 62)
    with pytest.raises(ValidationError):
        s.ReportTime(clock_time="12:05", timezone="A/" + "b" * 63)


def test_safe_error_keys_uuid_headers_and_pagination():
    for code, key in s.ERROR_MESSAGE_KEYS.items():
        s.ReportErrorEnvelope(error={"code": code, "message_key": key, "retryable": True})
    for payload in [dict(code="PREPARE_TIMEOUT", message_key="reporting.errors.tryAgain", retryable=True,
                         detail=TEXT),
                    dict(code="PREPARE_TIMEOUT", message_key="reporting.errors.generic", retryable=True)]:
        with pytest.raises(ValidationError):
            s.ReportError.model_validate(payload)
    s.IdempotencyHeaders(idempotency_key=ID)
    for key in ["fixture", ID.replace("-", ""), 1]:
        with pytest.raises(ValidationError):
            s.IdempotencyHeaders(idempotency_key=key)
    s.ReportReadQuery()
    for updates in [{"limit": 101}, {"limit": True}, {"cursor": "x" * 257}]:
        with pytest.raises(ValidationError):
            s.ReportReadQuery.model_validate(updates)


def test_all_models_generate_json_schema():
    for model in vars(s).values():
        if isinstance(model, type) and issubclass(model, s.ReportingModel):
            model.model_json_schema()
