"""Prepare route/pipeline tests with fictional values and no real DB/provider."""

import asyncio
from datetime import datetime, timezone
from io import StringIO
import logging
from uuid import UUID

from fastapi.testclient import TestClient
import pytest

from app.core.auth import CurrentUser
from app.core.logging import JsonFormatter
from app.modules.reports import prepare as prepare_module
from app.modules.reports import router as router_module
from app.modules.reports.prepare import PrepareCoordinator, PrepareError
from app.modules.reports.provider_tools import (
    NameAddressRedactionResult, ProviderAdapterError, SensitiveReplacementCount,
)
from app.shared.schemas.reporting import PrepareReportRequest, PreparationResponse
from main import create_app


ID1 = UUID("00000000-0000-4000-8000-000000000001")
ID2 = UUID("00000000-0000-4000-8000-000000000002")
ID3 = UUID("00000000-0000-4000-8000-000000000003")


def check(condition):
    if not condition:
        raise AssertionError("prepare_privacy_or_contract_check_failed")


def payload(**changes):
    return PrepareReportRequest.model_validate({
        "country": "lk", "region": "western", "draft_id": str(ID1), "operation_id": str(ID2),
        "source_revision": 1, "input_method": "text",
        "confirmed_text": "Fictional Nila called 0770000000 at 6.125 80.250.",
        **changes,
    })


def ready(location=None):
    return PreparationResponse.model_validate({
        "preparation_id": str(ID3), "draft_id": str(ID1), "source_revision": 1,
        "country": "lk", "region": "western", "status": "ready",
        "created_at": "2026-11-26T10:00:00Z", "expires_at": "2026-11-27T10:00:00Z",
        "redacted_source_text": "Fictional [PERSON_1] called [PHONE_1].",
        "english_text": "Fictional [PERSON_1] called [PHONE_1].", "language": "en",
        "language_source": "detected", "translation_status": "not_required",
        "location_kind": location["kind"] if location else None, "location": location,
    })


class FakeRepository:
    def __init__(self, replay=False):
        self.calls, self.replay = [], replay
        self.prepared = None

    def accept_prepare_operation(self, scope, **kwargs):
        self.calls.append(("accept", scope, kwargs))
        return {"state": "completed" if self.replay else "in_progress", "generation": 1,
                "lease_token": str(ID3), "result_id": str(ID3) if self.replay else None,
                "replayed": self.replay}

    def publish_report_preparation(self, scope, **kwargs):
        self.calls.append(("publish", scope, kwargs))
        self.prepared = kwargs
        return {"preparation_id": str(ID3), "expires_at": "2026-11-27T10:00:00Z"}

    def get_preparation(self, scope, preparation_id):
        self.calls.append(("get", scope, preparation_id))
        location = None if self.prepared is None else self.prepared["location"].model_dump(mode="json") if self.prepared["location"] else None
        return ready(location)


class FakeNameRedactor:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    async def redact_identifiers(self, text, language):
        self.calls.append((text, language))
        if self.fail:
            raise ProviderAdapterError("NAME_REDACTION_INVALID")
        check("0770000000" not in text)
        return NameAddressRedactionResult(text.replace("Nila", "[PERSON_1]"),
                                          (SensitiveReplacementCount("PERSON", 1),))


class FakeLanguageModel:
    def __init__(self, label="en"):
        self.calls, self.label = [], label

    async def __call__(self, **kwargs):
        self.calls.append(kwargs)
        check("Nila" not in kwargs["user_content"] and "0770000000" not in kwargs["user_content"])
        return self.label


class FakeTranslator:
    def __init__(self):
        self.calls = []

    async def translate(self, text, language, target="en"):
        self.calls.append((text, language, target))
        check("Nila" not in text and "0770000000" not in text)
        return "Fictional translated [PERSON_1] [PHONE_1]."


def coordinator(repository=None, redactor=None, model=None, translator=None):
    return PrepareCoordinator(repository=repository or FakeRepository(), name_redactor=redactor or FakeNameRedactor(),
                              language_model=model or FakeLanguageModel(), translator=translator or FakeTranslator())


@pytest.mark.asyncio
async def test_prepare_order_redacted_boundary_and_coarse_location():
    repository, redactor, model, translator = FakeRepository(), FakeNameRedactor(), FakeLanguageModel("si"), FakeTranslator()
    result = await PrepareCoordinator(repository, redactor, translator, model).prepare(payload(location={
        "kind": "coordinates", "latitude": 6.125, "longitude": 80.25,
    }))
    check(result.preparation_id == ID3)
    check([call[0] for call in repository.calls] == ["accept", "publish", "get"])
    published = repository.prepared
    check(published["generation"] == 1 and published["lease_token"] == ID3)
    check(published["text"].redacted_source_text == redactor.calls[0][0].replace("Nila", "[PERSON_1]"))
    check(translator.calls and published["location"].kind == "coarse_point")
    output = result.model_dump(mode="json")
    check("0770000000" not in str(output) and "Nila" not in str(output))
    check("6.125" not in str(output) and "80.25" not in str(output))


@pytest.mark.asyncio
async def test_prepare_replay_returns_ready_without_tools_or_republish():
    repository, redactor, translator = FakeRepository(replay=True), FakeNameRedactor(), FakeTranslator()
    result = await coordinator(repository, redactor, FakeLanguageModel(), translator).prepare(payload())
    check(result.status == "ready" and [call[0] for call in repository.calls] == ["accept", "get"])
    check(not redactor.calls and not translator.calls)


@pytest.mark.asyncio
async def test_name_redaction_failure_never_publishes_raw_content():
    repository = FakeRepository()
    with pytest.raises(PrepareError) as caught:
        await coordinator(repository, FakeNameRedactor(fail=True)).prepare(payload())
    check(caught.value.code == "NAME_REDACTION_INVALID")
    check([call[0] for call in repository.calls] == ["accept"])
    check(repository.prepared is None)


@pytest.mark.asyncio
async def test_district_must_match_configured_region_before_publish():
    repository = FakeRepository()
    with pytest.raises(PrepareError) as caught:
        await coordinator(repository).prepare(payload(location={"kind": "district", "district_id": "kandy"}))
    check(caught.value.code == "DISTRICT_INVALID")
    check([call[0] for call in repository.calls] == ["accept"])


@pytest.mark.asyncio
async def test_total_deadline_maps_to_try_again(monkeypatch):
    class SlowName(FakeNameRedactor):
        async def redact_identifiers(self, text, language):
            await asyncio.sleep(1)
    monkeypatch.setattr(prepare_module, "PREPARE_DEADLINE_SECONDS", 0.01)
    with pytest.raises(PrepareError) as caught:
        await coordinator(redactor=SlowName()).prepare(payload())
    check(caught.value.code == "PREPARE_TIMEOUT")


class RouteCoordinator:
    def __init__(self, outcome=None):
        self.outcome = outcome

    async def prepare(self, value):
        if isinstance(self.outcome, Exception):
            raise self.outcome
        return self.outcome or ready()


@pytest.fixture
def route_client(monkeypatch, caplog):
    output = StringIO()
    handler = logging.StreamHandler(output)
    handler.setFormatter(JsonFormatter())
    monkeypatch.setattr(logging.getLogger("safestep"), "handlers", [handler, caplog.handler])
    app = create_app()
    with TestClient(app) as client:
        yield client, output


def sentinels():
    text = "Fictional route sentinel 0770000000 Nila"
    return text, "0770000000", "Nila", 6.125, 80.25


@pytest.mark.parametrize("mode", ["validation", "fourxx", "fivexx"])
def test_prepare_route_never_leaks_body_values_or_logs(route_client, monkeypatch, caplog, mode):
    client, output = route_client
    text, phone, name, latitude, longitude = sentinels()
    body = {"country": "lk", "region": "western", "draft_id": str(ID1), "operation_id": str(ID2),
            "source_revision": 1, "input_method": "text", "confirmed_text": text,
            "location": {"kind": "coordinates", "latitude": latitude, "longitude": longitude}}
    if mode == "validation":
        body["source_revision"] = 0
    elif mode == "fourxx":
        monkeypatch.setattr(router_module, "build_prepare_coordinator", lambda user: RouteCoordinator(PrepareError("NAME_REDACTION_INVALID")))
    else:
        monkeypatch.setattr(router_module, "build_prepare_coordinator", lambda user: RouteCoordinator(RuntimeError(text)))
    response = client.post("/reports/prepare", json=body, headers={"X-Dev-Role": "traveller"})
    check(response.status_code == (422 if mode == "validation" else 502 if mode == "fourxx" else 500))
    visible = response.text + output.getvalue() + caplog.text
    for value in (text, phone, name, latitude, longitude):
        check(str(value) not in visible)
    for record in caplog.records:
        check(record.exc_info is None and str(text) not in str(record.__dict__))
    if mode != "validation":
        check(set(response.json()) == {"error"} and set(response.json()["error"]) == {"code", "message_key", "retryable"})


@pytest.mark.parametrize("code,expected", [
    ("NAME_REDACTION_INVALID", "NAME_REDACTION_INVALID"),
    ("NAME_REDACTION_FAILED", "NAME_REDACTION_FAILED"),
    ("TRANSLATION_INVALID", "TRANSLATION_INVALID"),
    ("private provider body and credential sentinel", "INTERNAL_ERROR"),
])
def test_processing_errors_log_only_allowlisted_codes(route_client, monkeypatch, caplog, code, expected):
    client, output = route_client
    monkeypatch.setattr(router_module, "build_prepare_coordinator",
        lambda user: RouteCoordinator(PrepareError(code)))
    body = {"country": "lk", "region": "western", "draft_id": str(ID1), "operation_id": str(ID2),
            "source_revision": 1, "input_method": "text", "confirmed_text": "A fictional incident was reported."}
    response = client.post("/reports/prepare", json=body,
                           headers={"X-Dev-Role": "traveller"})
    assert response.status_code in (500, 502)
    assert response.json()["error"]["code"] == expected
    assert f"report_processing_failed code={expected}" in output.getvalue()
    assert "credential sentinel" not in output.getvalue() + caplog.text + response.text
    assert all(record.exc_info is None for record in caplog.records)
