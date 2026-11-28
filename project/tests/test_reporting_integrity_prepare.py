"""Pre-save Integrity integration with no live database or provider calls."""

from unittest.mock import Mock

from fastapi.testclient import TestClient
import pytest

from app.agents.integrity.identifying_details import IdentifyingDetailResult, IdentifierFinding
from app.agents.integrity.redaction import RedactionRecheckResult
from app.modules.reports import prepare as prepare_module
from app.modules.reports import router as router_module
from app.modules.reports.prepare import PrepareCoordinator, PrepareError
from app.modules.reports.provider_tools import NameAddressRedactionResult
from app.shared.schemas.reporting import PreparationResponse
from main import create_app
from test_reporting_prepare import (
    FakeLanguageModel, FakeNameRedactor, FakeRepository, FakeTranslator, coordinator, payload,
)


class SavedPreparationRepository(FakeRepository):
    """Return exactly the text handed to persistence, rather than a fixed sample."""

    def get_preparation(self, scope, preparation_id):
        response = super().get_preparation(scope, preparation_id)
        if self.prepared is None:
            return response
        return PreparationResponse.model_validate({
            **response.model_dump(), **self.prepared["text"].model_dump(),
        })


@pytest.mark.asyncio
async def test_remaining_source_and_translation_identifiers_are_cleaned_before_publish(monkeypatch):
    events = []
    original_tool = prepare_module.redact_and_recheck

    def integrity(text):
        events.append("integrity")
        return original_tool(text)

    class Repository(SavedPreparationRepository):
        def publish_report_preparation(self, *args, **kwargs):
            events.append("publish")
            return super().publish_report_preparation(*args, **kwargs)

    class NameRedactor(FakeNameRedactor):
        async def redact_identifiers(self, text, language):
            events.append("name_redaction")
            result = await super().redact_identifiers(text, language)
            return NameAddressRedactionResult(result.text + " Contact person@example.invalid.", result.replacements)

    class LanguageModel(FakeLanguageModel):
        async def __call__(self, **kwargs):
            events.append("classify")
            assert "person@example.invalid" not in kwargs["user_content"]
            assert "[EMAIL_1]" in kwargs["user_content"]
            return await super().__call__(**kwargs)

    class Translator(FakeTranslator):
        async def translate(self, text, language, target="en"):
            events.append("translate")
            assert "person@example.invalid" not in text
            await super().translate(text, language, target)
            return "Fictional translated [PERSON_1] [PHONE_1] [EMAIL_1]. Call 0770000000."

    monkeypatch.setattr(prepare_module, "redact_and_recheck", integrity)
    repository = Repository()
    result = await PrepareCoordinator(repository, NameRedactor(), Translator(), LanguageModel("si")).prepare(payload())
    assert events == ["name_redaction", "integrity", "classify", "translate", "integrity", "publish"]
    stored = repository.prepared["text"]
    assert "[EMAIL_1]" in stored.redacted_source_text
    assert stored.english_text.endswith("Call [PHONE_2].")
    assert result.redacted_source_text == stored.redacted_source_text
    assert result.english_text == stored.english_text
    for value in ("person@example.invalid", "0770000000", "Nila"):
        assert value not in stored.model_dump_json()
        assert value not in result.model_dump_json()


@pytest.mark.asyncio
async def test_english_report_keeps_identical_source_and_english_copy(monkeypatch):
    tool = Mock(wraps=prepare_module.redact_and_recheck)
    monkeypatch.setattr(prepare_module, "redact_and_recheck", tool)
    repository = SavedPreparationRepository()
    translator = FakeTranslator()
    result = await coordinator(repository=repository, translator=translator).prepare(
        payload(confirmed_text="Contact person@example.invalid about an incident."))
    assert result.redacted_source_text == "Contact [EMAIL_1] about an incident."
    assert result.redacted_source_text == result.english_text
    assert result.translation_status == "not_required"
    assert not translator.calls
    tool.assert_called_once()


@pytest.mark.parametrize("outcome", [
    RedactionRecheckResult(status="unavailable"),
    RedactionRecheckResult(status="not_checked"),
    RedactionRecheckResult(status="insufficient_text"),
    RedactionRecheckResult(status="identifiers_remain", recheck=IdentifyingDetailResult(
        status="partial", patterns_checked=True, findings=(IdentifierFinding(category="email_address", count=1),))),
    RedactionRecheckResult.model_construct(status="partial", cleaned_text="unchecked-private-text"),
])
@pytest.mark.asyncio
async def test_unverified_source_stops_language_processing_and_all_text_persistence(monkeypatch, outcome):
    monkeypatch.setattr(prepare_module, "redact_and_recheck", lambda text: outcome)
    repository, language, translator = SavedPreparationRepository(), FakeLanguageModel(), FakeTranslator()
    with pytest.raises(PrepareError) as error:
        await coordinator(repository=repository, model=language, translator=translator).prepare(payload())
    assert error.value.code == "PROCESSING_UNAVAILABLE"
    assert [call[0] for call in repository.calls] == ["accept"]  # metadata claim only; no narrative
    assert repository.prepared is None
    assert not language.calls and not translator.calls


@pytest.mark.asyncio
async def test_failed_translation_recheck_never_saves_either_text(monkeypatch):
    original_tool = prepare_module.redact_and_recheck
    tool = Mock(side_effect=[original_tool("Fictional [PERSON_1] [PHONE_1]."),
                             RedactionRecheckResult(status="unavailable")])
    monkeypatch.setattr(prepare_module, "redact_and_recheck", tool)
    repository = SavedPreparationRepository()
    with pytest.raises(PrepareError) as error:
        await coordinator(repository=repository, model=FakeLanguageModel("si")).prepare(payload())
    assert error.value.code == "PROCESSING_UNAVAILABLE" and tool.call_count == 2
    assert repository.prepared is None and [call[0] for call in repository.calls] == ["accept"]


@pytest.mark.asyncio
async def test_completed_replay_does_not_reprocess_or_republish_text(monkeypatch):
    tool = Mock()
    monkeypatch.setattr(prepare_module, "redact_and_recheck", tool)
    repository = SavedPreparationRepository(replay=True)
    result = await coordinator(repository=repository).prepare(payload())
    assert result.status == "ready"
    assert [call[0] for call in repository.calls] == ["accept", "get"]
    tool.assert_not_called()


def test_phone_prepare_endpoint_returns_the_copy_actually_sent_to_storage(monkeypatch):
    repository = SavedPreparationRepository()
    pipeline = coordinator(repository=repository)
    monkeypatch.setattr(router_module, "build_prepare_coordinator", lambda user: pipeline)
    request = payload(confirmed_text="Contact person@example.invalid about an incident.")
    body = {**request.model_dump(mode="json", exclude_none=True), "confirmed_text": request.confirmed_text.get_secret_value()}
    with TestClient(create_app()) as client:
        response = client.post("/reports/prepare", json=body, headers={"X-Dev-Role": "traveller"})
    assert response.status_code == 200
    assert response.json()["redacted_source_text"] == "Contact [EMAIL_1] about an incident."
    assert repository.prepared["text"].redacted_source_text == response.json()["redacted_source_text"]
    assert "person@example.invalid" not in response.text


def test_phone_endpoint_returns_safe_retryable_error_if_integrity_raises(monkeypatch, caplog):
    repository = SavedPreparationRepository()
    pipeline = coordinator(repository=repository)
    monkeypatch.setattr(router_module, "build_prepare_coordinator", lambda user: pipeline)
    monkeypatch.setattr(prepare_module, "redact_and_recheck", Mock(side_effect=RuntimeError("private-tool-diagnostic")))
    request = payload(confirmed_text="Contact person@example.invalid about an incident.")
    body = {**request.model_dump(mode="json", exclude_none=True), "confirmed_text": request.confirmed_text.get_secret_value()}
    with TestClient(create_app()) as client:
        response = client.post("/reports/prepare", json=body, headers={"X-Dev-Role": "traveller"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "PROCESSING_UNAVAILABLE"
    assert response.json()["error"]["retryable"]
    assert repository.prepared is None
    for value in ("private-tool-diagnostic", "person@example.invalid", "confirmed_text"):
        assert value not in response.text + caplog.text
