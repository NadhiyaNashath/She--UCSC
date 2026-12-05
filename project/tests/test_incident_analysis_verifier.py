"""Verifier (second opinion), critic switch, second_opinion fallback and the garbage rule."""

import pytest

from app.agents.incident_analysis.job import apply_garbage_confidence_safeguard, looks_like_noise
from app.agents.incident_analysis.severity_assessor import MockSeverityAssessor
from app.core.config import Settings
from app.modules.reports.analysis_review import MockIncidentAnalysisReviewer, MockIncidentAnalysisReviser
from test_reporting_incident_analysis_review import (
    PRIVATE,
    REDACTED,
    REPORT_ID,
    CapturedLogger,
    FakeClassifier,
    FakeRepository,
    analysis,
    assessment,
    completion,
    critique,
    make_job,
)


async def run(classifier_output, assessor, verifier_output=None, *, verifier_failure=False, **options):
    repository, logger = FakeRepository(), CapturedLogger()
    verifier = None
    if verifier_output is not None or verifier_failure:
        verifier = FakeClassifier(verifier_output, failure=verifier_failure)
    reviewer = MockIncidentAnalysisReviewer([critique()])
    await make_job(repository, FakeClassifier(classifier_output), assessor, reviewer,
                   MockIncidentAnalysisReviser(), logger, verifier=verifier, **options)(REPORT_ID, "lk", "western")
    return repository, logger, reviewer, verifier


@pytest.mark.asyncio
async def test_agreement_completes_without_a_case():
    repository, logger, _, verifier = await run(
        analysis(severity="medium"), MockSeverityAssessor([assessment("medium")]),
        analysis(severity="medium"), critic_enabled=False)
    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert saved[2]["escalate"] is False and saved[2]["reason"] is None
    assert len(verifier.calls) == 1 and "stage=verifier reason_code=agree" in logger.text


@pytest.mark.asyncio
async def test_severity_disagreement_keeps_the_higher_severity():
    repository, logger, _, _ = await run(
        analysis(severity="medium"), MockSeverityAssessor([assessment("medium")]),
        analysis(severity="high"), critic_enabled=False)
    saved = completion(repository)
    # High severity escalates on its own, at high priority.
    assert saved[1][4].severity == "high"
    assert saved[2]["escalate"] is True and saved[2]["priority"] == "high"
    assert saved[2]["reason"] == "high_severity"
    assert "reason_code=severity_differs" in logger.text


@pytest.mark.asyncio
async def test_a_lower_second_opinion_never_lowers_severity_but_sends_it_to_a_person():
    repository, _, _, _ = await run(
        analysis(severity="medium"), MockSeverityAssessor([assessment("medium")]),
        analysis(severity="low"), critic_enabled=False)
    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert (saved[2]["escalate"], saved[2]["priority"], saved[2]["reason"]) == (
        True, "standard", "reviewer_disagreement")


@pytest.mark.asyncio
async def test_type_disagreement_keeps_the_classifier_type_and_sends_it_to_a_person():
    repository, logger, _, _ = await run(
        analysis(incident_type="stalking", severity="medium"), MockSeverityAssessor([assessment("medium")]),
        analysis(incident_type="threat", severity="medium"), critic_enabled=False)
    saved = completion(repository)
    assert saved[1][4].incident_type == "stalking"
    assert saved[2]["reason"] == "reviewer_disagreement" and saved[2]["priority"] == "standard"
    assert "reason_code=type_differs" in logger.text
    assert PRIVATE not in logger.text and REDACTED not in logger.text


@pytest.mark.asyncio
async def test_unknown_against_garbage_is_not_a_disagreement():
    repository, _, _, _ = await run(
        analysis(incident_type="unknown", severity="unknown", confidence=0.9),
        MockSeverityAssessor([assessment("unknown")]),
        analysis(incident_type="garbage", severity="unknown", confidence=0.9), critic_enabled=False)
    assert completion(repository)[2]["escalate"] is False


@pytest.mark.asyncio
async def test_a_failed_verifier_changes_nothing():
    repository, logger, _, _ = await run(
        analysis(severity="medium"), MockSeverityAssessor([assessment("medium")]),
        verifier_failure=True, critic_enabled=False)
    saved = completion(repository)
    assert saved[1][4].severity == "medium" and saved[2]["escalate"] is False
    assert "reason_code=verifier_unavailable" in logger.text


@pytest.mark.asyncio
async def test_critic_disabled_makes_no_critic_or_self_consistency_calls():
    assessor = MockSeverityAssessor([assessment("medium", confidence=0.3)])
    repository, _, reviewer, _ = await run(analysis(severity="low"), assessor, critic_enabled=False)
    assert completion(repository)[1][4].severity == "medium"
    assert reviewer.calls == [] and len(assessor.calls) == 1


@pytest.mark.asyncio
async def test_critic_stays_on_by_default():
    _, _, reviewer, _ = await run(analysis(severity="low"), MockSeverityAssessor([assessment("medium")]))
    assert len(reviewer.calls) == 1


@pytest.mark.asyncio
async def test_second_opinion_policy_uses_its_severity_when_the_assessor_fails():
    repository, logger, reviewer, _ = await run(
        analysis(severity="low"), MockSeverityAssessor(failure=True), analysis(severity="medium"),
        assessor_failure_policy="second_opinion")
    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert reviewer.calls == []
    assert "reason_code=assessor_unavailable_second_opinion" in logger.text


@pytest.mark.asyncio
async def test_second_opinion_policy_without_a_second_opinion_fails_to_human_review():
    repository, _, _, _ = await run(
        analysis(severity="low"), MockSeverityAssessor(failure=True), verifier_failure=True,
        assessor_failure_policy="second_opinion")
    assert any(call[0] == "fail" for call in repository.calls)
    assert not any(call[0] == "complete" for call in repository.calls)


def test_settings_default_to_the_verifier_without_the_critic():
    settings = Settings(_env_file=None)
    assert settings.report_analysis_verifier_enabled is True
    assert settings.report_severity_critic_enabled is False
    assert Settings(_env_file=None, report_severity_assessor_failure_policy="second_opinion")


@pytest.mark.parametrize("text", [
    "asdfgh qwerty zxcvb", "zzzzzzzzzzzzzzzz", "?!?! ... ?!?!", "123123123123123",
    "qwertyuiop lkjhgf", "!!! ??? ... !!!", "sdfjkl asdfjkl zxcvbn",
])
def test_plain_noise_keeps_garbage_at_any_confidence(text):
    assert looks_like_noise(text)
    output = apply_garbage_confidence_safeguard(analysis(incident_type="garbage", confidence=0.0), text)
    assert output.incident_type == "garbage"


@pytest.mark.parametrize("text", [
    "Please call me back about the thing that happened.", "He followed me.", "mata baya",
    "Something felt off at the station today.", "බස් එකේදී", "Unintelligible repeated sounds.",
])
def test_meaningful_text_labelled_garbage_at_low_confidence_becomes_unknown(text):
    assert not looks_like_noise(text)
    output = apply_garbage_confidence_safeguard(analysis(incident_type="garbage", confidence=0.5), text)
    assert output.incident_type == "unknown"


def test_without_text_confidence_alone_decides():
    assert apply_garbage_confidence_safeguard(analysis(incident_type="garbage", confidence=0.0)).incident_type == "unknown"
    assert apply_garbage_confidence_safeguard(analysis(incident_type="garbage", confidence=0.9)).incident_type == "garbage"
