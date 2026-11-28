"""Privacy ordering, timeout fallback and persisted assessment transport."""

from unittest.mock import AsyncMock

import pytest

from app.modules.reports.prepare import PrepareCoordinator
from app.shared.schemas.reporting import ReportContextAssessment, CreateReportRequest
from test_reporting_prepare import FakeRepository, FakeNameRedactor, FakeTranslator, FakeLanguageModel, payload
from test_reporting_repository import setup, create_request, SCOPE, P, D, O, L


@pytest.mark.asyncio
async def test_assessment_only_receives_processed_copies_and_is_persisted():
    repository = FakeRepository()
    analyzer = AsyncMock()
    assessment = ReportContextAssessment(status="assessed", clock_time="17:30", period="evening")
    analyzer.assess.return_value = assessment
    coordinator = PrepareCoordinator(repository, FakeNameRedactor(), FakeTranslator(), FakeLanguageModel("si"),
        context_analyzer=analyzer)
    await coordinator.prepare(payload())
    source, english = analyzer.assess.call_args.args
    assert "0770000000" not in source + english and "Nila" not in source + english
    assert "[PERSON_1]" in source and "[PHONE_1]" in english
    assert repository.prepared["context"] == assessment


@pytest.mark.asyncio
async def test_context_failure_keeps_a_manual_questionnaire_instead_of_guessing():
    repository = FakeRepository()
    analyzer = AsyncMock()
    analyzer.assess.side_effect = RuntimeError("private-provider-diagnostics")
    await PrepareCoordinator(repository, FakeNameRedactor(), FakeTranslator(), FakeLanguageModel(),
        context_analyzer=analyzer).prepare(payload())
    assert repository.prepared["context"] == ReportContextAssessment()
    assert "private" not in repository.prepared["context"].model_dump_json()


def test_saved_preparation_response_preserves_context(setup):
    repository, client = setup
    # This test covers the publishing RPC; source/private context never enters it.
    from test_reporting_repository import prepared
    assessment = ReportContextAssessment(status="assessed", period="night", street_lighting="working")
    client.results = [{"preparation_id": str(P), "expires_at": "2099-01-01T00:00:00Z"}]
    repository.publish_report_preparation(SCOPE, draft_id=D, operation_id=O, generation=1, lease_token=L,
        source_revision=1, input_method="text", text=prepared(), context=assessment)
    name, arguments = client.calls[0]
    assert name == "publish_report_preparation_with_context"
    assert arguments["p_context"] == assessment.model_dump(mode="json")


def test_streetlight_answers_allow_only_the_four_required_choices():
    for invalid in ("unknown", "prefer_not_to_say", "daylight", "skip"):
        with pytest.raises(ValueError):
            CreateReportRequest.model_validate({**create_request().model_dump(), "street_lighting": invalid})
