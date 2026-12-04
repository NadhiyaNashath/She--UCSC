"""Severity assessor, critic, reviser, and orchestration tests."""

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import SecretStr, TypeAdapter, ValidationError

from app.agents.incident_analysis.job import IncidentAnalysisJob
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.severity_assessor import (
    SEVERITY_ASSESSOR_SYSTEM_PROMPT,
    GroqSeverityAssessor,
    MockSeverityAssessor,
    SeverityAssessment,
    SeverityAssessorError,
    parse_severity_assessment,
)
from app.core.config import Settings
from app.modules.reports.analysis_review import (
    INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION,
    INCIDENT_ANALYSIS_REVIEW_PROMPT_VERSION,
    INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT,
    INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT,
    AnalysisReviewError,
    GroqIncidentAnalysisReviewer,
    GroqIncidentAnalysisReviser,
    IncidentAnalysisReview,
    MockIncidentAnalysisReviewer,
    MockIncidentAnalysisReviser,
    ReportCaseReason,
)
from app.modules.reports.provider_tools import ProviderAdapterError
from severity_support import severity_result

REPORT_ID = UUID("00000000-0000-4000-8000-000000000042")
TOKEN = UUID("00000000-0000-4000-8000-000000000043")
ENGLISH = "Fictional report text."
REDACTED = "Fictional report text [PERSON_1]."
PRIVATE = "private report sentinel"


def analysis(**changes):
    return IncidentAnalysisOutput.model_validate({
        "incident_type": "physical_harassment",
        "severity": "low",
        "confidence": 0.75,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "A fictional event was described.",
        **changes,
    })


def critique(reason_code="agree", factor_values=None):
    return {
        "reason_code": reason_code,
        "factor_values": factor_values or {"physical_contact": "no"},
    }


WEAPON = {"weapon_involved": "yes"}


def assessment(severity="medium", confidence=0.9, factor_values=None):
    return severity_result(severity, confidence, factor_values)


class CapturedLogger:
    def __init__(self):
        self.messages = []

    def info(self, message, *args):
        self.messages.append(message % args)

    def warning(self, message, *args):
        self.messages.append(message % args)

    @property
    def text(self):
        return " ".join(self.messages)


class FakeRepository:
    def __init__(self):
        self.calls = []
        self.report = SimpleNamespace(
            english_text=PRIVATE,
            redacted_source_text=REDACTED,
            subject="me",
            time_period="morning",
        )

    def start_report_analysis(self, report_id, country, region):
        self.calls.append(("start", report_id, country, region))
        return SimpleNamespace(state="pending", generation_token=TOKEN)

    def get_report_analysis_input(self, report_id, country, region):
        self.calls.append(("read", report_id, country, region))
        return self.report

    def complete_report_analysis(self, *args, **kwargs):
        self.calls.append(("complete", args, kwargs))

    def fail_report_analysis(self, *args):
        self.calls.append(("fail", args))


class FakeClassifier:
    def __init__(self, result=None, *, failure=False):
        self.result = result or analysis()
        self.failure = failure
        self.calls = []

    async def classify(self, **kwargs):
        self.calls.append(kwargs)
        if self.failure:
            raise RuntimeError("private classifier response")
        return self.result


def make_job(
    repository,
    classifier,
    assessor,
    reviewer,
    reviser,
    logger,
    **options,
):
    return IncidentAnalysisJob(
        repository,
        classifier,
        reviewer,
        reviser,
        severity_assessor=assessor,
        model_id="mock-model",
        logger=logger,
        **options,
    )


def completion(repository):
    return next(call for call in repository.calls if call[0] == "complete")


@pytest.mark.asyncio
async def test_assessor_validates_schema_and_prompt_requires_factor_first():
    validated = SeverityAssessment.model_validate(assessment(
        "medium",
        factor_values={"repetition_or_persistence": "yes"},
    ))
    assert validated.severity == "medium"
    assert "First evaluate every factor" in SEVERITY_ASSESSOR_SYSTEM_PROMPT
    assert SEVERITY_ASSESSOR_SYSTEM_PROMPT.count("LOW ") == 2
    assert SEVERITY_ASSESSOR_SYSTEM_PROMPT.count("MEDIUM ") == 2
    assert SEVERITY_ASSESSOR_SYSTEM_PROMPT.count("HIGH ") == 2
    assert "repetition_or_persistence" in validated.factors.values_only()


@pytest.mark.parametrize("note", [
    "quoted report: 'followed me'",
    "one two three four five six seven eight nine ten eleven",
])
def test_assessor_rejects_long_or_quoted_factor_notes(note):
    payload = assessment()
    payload["factors"]["injury"]["evidence_note"] = note
    with pytest.raises(ValidationError):
        SeverityAssessment.model_validate(payload)


def _nested(payload):
    """The gpt-oss brace slip: top-level fields emitted inside factors."""
    factors = dict(payload["factors"])
    for name in ("severity", "confidence", "rationale"):
        factors[name] = payload[name]
    return {"factors": factors}


def test_parser_moves_fields_nested_inside_factors_back_to_top_level():
    parsed = parse_severity_assessment(json.dumps(_nested(assessment("high", 0.95))))
    assert parsed.severity == "high"
    assert float(parsed.confidence) == 0.95
    assert set(parsed.factors.values_only()) == set(assessment()["factors"])


@pytest.mark.parametrize("payload", [
    # A key present at both levels stays ambiguous and is rejected.
    {**_nested(assessment()), "severity": "low"},
    # Any other unexpected key inside factors is still rejected.
    {**assessment(), "factors": {**assessment()["factors"], "note": "extra"}},
    # A missing factor is not invented.
    {**assessment(), "factors": {
        name: value for name, value in assessment()["factors"].items() if name != "injury"
    }},
])
def test_parser_keeps_strict_validation_for_other_shapes(payload):
    with pytest.raises(ValidationError):
        parse_severity_assessment(json.dumps(payload))


@pytest.mark.asyncio
async def test_severity_stages_judge_without_classifier_red_flags_which_still_escalate():
    repository, logger = FakeRepository(), CapturedLogger()
    assessor = MockSeverityAssessor([assessment("medium")])
    reviewer = MockIncidentAnalysisReviewer([critique()])
    await make_job(
        repository,
        FakeClassifier(analysis(severity="medium", red_flags=["in_danger_now"])),
        assessor,
        reviewer,
        MockIncidentAnalysisReviser(),
        logger,
    )(REPORT_ID, "lk", "western")

    assert assessor.calls[0]["red_flags"] == []
    assert reviewer.calls[0]["red_flags"] == []
    saved = completion(repository)
    assert saved[1][4].red_flags == ["in_danger_now"]
    assert saved[1][4].severity == "medium"
    assert saved[2]["escalate"] is True and saved[2]["reason"] == "red_flag"


@pytest.mark.asyncio
async def test_groq_assessor_and_reviser_accept_the_nested_brace_slip(monkeypatch):
    nested = json.dumps(_nested(assessment("medium")))

    async def fake_post(*args, **kwargs):
        return {"choices": [{"finish_reason": "stop", "message": {"content": nested}}]}

    assessor = GroqSeverityAssessor(Settings(_env_file=None))
    monkeypatch.setattr(assessor, "_post", fake_post)
    assessed = await assessor.assess(
        report_text=REDACTED, incident_type="stalking", red_flags=[],
    )
    assert assessed.severity == "medium"

    reviser = GroqIncidentAnalysisReviser(Settings(_env_file=None))
    monkeypatch.setattr(reviser, "_post", fake_post)
    revised = await reviser.revise(
        report_text=REDACTED,
        incident_type="stalking",
        red_flags=[],
        assessments=[assessed],
        critique=IncidentAnalysisReview.model_validate(critique("severity_too_low")),
    )
    assert revised.severity == "medium"


@pytest.mark.asyncio
async def test_groq_assessor_sends_only_structured_redacted_context(monkeypatch):
    adapter = GroqSeverityAssessor(Settings(
        _env_file=None,
        groq_api_key=SecretStr("fictional-test-key"),
        groq_translation_model="fictional-severity-model",
    ))
    captured = {}

    async def fake_post(path, timeout, operation, **kwargs):
        captured.update(path=path, timeout=timeout, operation=operation, body=kwargs["json"])
        return {"choices": [{
            "finish_reason": "stop",
            "message": {"content": json.dumps(assessment("high"))},
        }]}

    monkeypatch.setattr(adapter, "_post", fake_post)
    result = await adapter.assess(
        report_text=REDACTED,
        incident_type="physical_harassment",
        red_flags=["weapon"],
    )
    body = captured["body"]
    sent = json.loads(body["messages"][1]["content"])
    assert result.severity == "high"
    assert captured["timeout"] == 20.0
    assert captured["operation"] == "SEVERITY_ASSESSMENT"
    assert body["model"] == "fictional-severity-model"
    assert body["tools"] == [] and body["tool_choice"] == "none"
    assert sent == {
        "report_text": REDACTED,
        "incident_type": "physical_harassment",
        "red_flags": ["weapon"],
    }
    assert PRIVATE not in json.dumps(sent)
    assert "few words" in SEVERITY_ASSESSOR_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_groq_critic_and_reviser_adapters_use_fixed_contracts(monkeypatch):
    critic_adapter = GroqIncidentAnalysisReviewer(Settings(_env_file=None))
    critic_captured = {}

    async def critic_post(path, timeout, operation, **kwargs):
        critic_captured.update(timeout=timeout, operation=operation, body=kwargs["json"])
        return {"choices": [{
            "finish_reason": "stop",
            "message": {"content": json.dumps(critique("severity_too_low", {
                "repetition_or_persistence": "yes",
            }))},
        }]}

    monkeypatch.setattr(critic_adapter, "_post", critic_post)
    initial = SeverityAssessment.model_validate(assessment("low"))
    critic_result = await critic_adapter.review(
        report_text=REDACTED,
        incident_type="physical_harassment",
        red_flags=[],
        assessments=[initial],
    )
    sent = json.loads(critic_captured["body"]["messages"][1]["content"])
    assert critic_result.reason_code == "severity_too_low"
    assert critic_captured["operation"] == "SEVERITY_CRITIC"
    assert set(sent) == {
        "report_text", "incident_type", "red_flags", "assessments",
    }
    assert "Under-estimating severity is the costly error" in INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT

    reviser_adapter = GroqIncidentAnalysisReviser(Settings(_env_file=None))
    reviser_captured = {}

    async def reviser_post(path, timeout, operation, **kwargs):
        reviser_captured.update(operation=operation, body=kwargs["json"])
        return {"choices": [{
            "finish_reason": "stop",
            "message": {"content": json.dumps(assessment("medium"))},
        }]}

    monkeypatch.setattr(reviser_adapter, "_post", reviser_post)
    revised = await reviser_adapter.revise(
        report_text=REDACTED,
        incident_type="physical_harassment",
        red_flags=[],
        assessments=[initial],
        critique=critic_result,
    )
    revised_payload = json.loads(reviser_captured["body"]["messages"][1]["content"])
    assert revised.severity == "medium"
    assert reviser_captured["operation"] == "SEVERITY_REVISION"
    assert revised_payload["critic"]["reason_code"] == "severity_too_low"
    assert "Factor notes must be short" in INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT


@pytest.mark.asyncio
async def test_critic_rejects_invalid_reason_codes_and_extra_fields(monkeypatch):
    adapter = GroqIncidentAnalysisReviewer(Settings(_env_file=None))

    async def fake_post(*args, **kwargs):
        return {"choices": [{
            "finish_reason": "stop",
            "message": {"content": json.dumps({
                "reason_code": "reject",
                "factor_values": {"injury": "yes"},
                "private": "do not retain",
            })},
        }]}

    monkeypatch.setattr(adapter, "_post", fake_post)
    with pytest.raises(AnalysisReviewError):
        await adapter.review(
            report_text=REDACTED,
            incident_type="physical_harassment",
            red_flags=[],
            assessments=[SeverityAssessment.model_validate(assessment())],
        )


@pytest.mark.asyncio
async def test_critic_adapter_marks_provider_failures_without_exposing_provider_details(monkeypatch):
    adapter = GroqIncidentAnalysisReviewer(Settings(_env_file=None))

    async def fail_post(*args, **kwargs):
        raise ProviderAdapterError("RATE_LIMITED")

    monkeypatch.setattr(adapter, "_post", fail_post)
    with pytest.raises(AnalysisReviewError) as error:
        await adapter.review(
            report_text=REDACTED,
            incident_type="physical_harassment",
            red_flags=[],
            assessments=[SeverityAssessment.model_validate(assessment())],
        )
    assert error.value.provider_error is True
    assert str(error.value) == "ANALYSIS_REVIEW_FAILED"


@pytest.mark.asyncio
async def test_agree_path_uses_assessor_severity_and_logs_factors_without_report_text():
    repository, logger = FakeRepository(), CapturedLogger()
    classifier = FakeClassifier(analysis(severity="high"))
    assessor = MockSeverityAssessor([assessment(
        "medium",
        factor_values={"repetition_or_persistence": "yes"},
    )])
    reviewer = MockIncidentAnalysisReviewer([critique()])
    job = make_job(repository, classifier, assessor, reviewer, MockIncidentAnalysisReviser(), logger)
    await job(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert saved[2]["escalate"] is False
    # The severity stages read the English text the classifier relies on.
    assert assessor.calls == [{
        "report_text": PRIVATE,
        "incident_type": "physical_harassment",
        "red_flags": [],
    }]
    assert reviewer.calls[0]["assessments"][0].severity == "medium"
    assert reviewer.calls[0]["incident_type"] == "physical_harassment"
    assert "stage=assessor" in logger.text and "factor_values=" in logger.text
    assert PRIVATE not in logger.text and REDACTED not in logger.text
    assert saved[2]["prompt_version"] == INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION


@pytest.mark.asyncio
async def test_critic_challenge_reviser_and_final_critic_are_limited_to_one_revision():
    repository, logger = FakeRepository(), CapturedLogger()
    assessor = MockSeverityAssessor([assessment("low")])
    reviewer = MockIncidentAnalysisReviewer([
        critique("severity_too_low", WEAPON),
        critique(),
    ])
    reviser = MockIncidentAnalysisReviser([assessment("high", factor_values=WEAPON)])
    await make_job(
        repository,
        FakeClassifier(analysis()),
        assessor,
        reviewer,
        reviser,
        logger,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert len(reviewer.calls) == 2
    assert len(reviser.calls) == 1
    assert reviser.calls[0]["critique"].reason_code == "severity_too_low"
    assert saved[1][4].severity == "high"
    assert saved[2]["escalate"] is True
    assert "stage=reviser reason_code=severity_too_low" in logger.text
    assert "stage=critic_after_revision" in logger.text


@pytest.mark.asyncio
async def test_critic_disagreement_does_not_escalate_when_final_severity_does_not():
    repository, logger = FakeRepository(), CapturedLogger()
    reviewer = MockIncidentAnalysisReviewer([
        critique("severity_too_high", {"repetition_or_persistence": "no", "victim_feels_unsafe": "no"}),
        critique(),
    ])
    reviser = MockIncidentAnalysisReviser([
        assessment("low", factor_values={"repetition_or_persistence": "no", "victim_feels_unsafe": "no"}),
    ])
    await make_job(
        repository,
        FakeClassifier(analysis()),
        MockSeverityAssessor([assessment(
            "medium", factor_values={"repetition_or_persistence": "yes", "victim_feels_unsafe": "yes"},
        )]),
        reviewer,
        reviser,
        logger,
    )(REPORT_ID, "lk", "western")
    saved = completion(repository)
    assert saved[1][4].severity == "low"
    assert saved[2]["escalate"] is False
    assert saved[2]["reason"] is None


@pytest.mark.asyncio
async def test_low_confidence_runs_parallel_samples_and_sends_all_to_critic():
    repository, logger = FakeRepository(), CapturedLogger()
    active = 0
    max_active = 0
    calls = 0

    class ConcurrentAssessor:
        async def assess(self, **kwargs):
            nonlocal active, max_active, calls
            calls += 1
            this_call = calls
            active += 1
            max_active = max(active, max_active)
            await asyncio.sleep(0.01)
            active -= 1
            return assessment("low" if this_call == 1 else "medium", 0.4 if this_call == 1 else 0.8)

    reviewer = MockIncidentAnalysisReviewer([critique()])
    await make_job(
        repository,
        FakeClassifier(),
        ConcurrentAssessor(),
        reviewer,
        MockIncidentAnalysisReviser(),
        logger,
        severity_self_consistency_threshold=0.65,
        severity_self_consistency_runs=3,
    )(REPORT_ID, "lk", "western")
    assert calls == 4
    assert max_active == 3
    assert len(reviewer.calls[0]["assessments"]) == 4
    assert "reason_code=low_confidence_triggered" in logger.text


@pytest.mark.asyncio
async def test_high_confidence_skips_self_consistency():
    repository, logger = FakeRepository(), CapturedLogger()
    assessor = MockSeverityAssessor([assessment("low", 0.95)])
    reviewer = MockIncidentAnalysisReviewer([critique()])
    await make_job(
        repository,
        FakeClassifier(),
        assessor,
        reviewer,
        MockIncidentAnalysisReviser(),
        logger,
    )(REPORT_ID, "lk", "western")
    assert len(assessor.calls) == 1
    assert len(reviewer.calls[0]["assessments"]) == 1


@pytest.mark.asyncio
async def test_assessor_timeout_fails_analysis_with_fixed_diagnostic():
    repository, logger = FakeRepository(), CapturedLogger()

    class SlowAssessor:
        async def assess(self, **kwargs):
            await asyncio.sleep(1)

    await make_job(
        repository,
        FakeClassifier(),
        SlowAssessor(),
        MockIncidentAnalysisReviewer([critique()]),
        MockIncidentAnalysisReviser(),
        logger,
        severity_assessor_timeout_seconds=0.01,
    )(REPORT_ID, "lk", "western")
    assert any(call[0] == "fail" for call in repository.calls)
    assert "code=analysis_timeout" in logger.text
    assert PRIVATE not in logger.text and REDACTED not in logger.text


@pytest.mark.asyncio
async def test_critic_invalid_reply_keeps_assessor_severity_instead_of_failing():
    repository, logger = FakeRepository(), CapturedLogger()
    reviser = MockIncidentAnalysisReviser()
    await make_job(
        repository,
        FakeClassifier(),
        MockSeverityAssessor([assessment("high")]),
        MockIncidentAnalysisReviewer(failure=True, provider_failure=False),
        reviser,
        logger,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "high"
    assert saved[2]["escalate"] is True
    assert saved[2]["severity_review_trace"] == [{"stage": "critic", "reason_code": "critic_unavailable"}]
    assert not any(call[0] == "fail" for call in repository.calls)
    assert reviser.calls == []
    assert PRIVATE not in logger.text and REDACTED not in logger.text


@pytest.mark.asyncio
async def test_post_revision_critic_invalid_reply_restores_assessor_severity_instead_of_failing():
    repository, logger = FakeRepository(), CapturedLogger()

    class CriticInvalidAfterRevision:
        def __init__(self):
            self.calls = 0

        async def review(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return IncidentAnalysisReview.model_validate(
                    critique("severity_too_low", {"weapon_involved": "yes"}),
                )
            raise AnalysisReviewError()

    await make_job(
        repository,
        FakeClassifier(),
        MockSeverityAssessor([assessment("medium")]),
        CriticInvalidAfterRevision(),
        MockIncidentAnalysisReviser([assessment("high", factor_values=WEAPON)]),
        logger,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert saved[2]["severity_review_trace"] == [{
        "stage": "critic_after_revision",
        "reason_code": "critic_unavailable",
    }]
    assert not any(call[0] == "fail" for call in repository.calls)


@pytest.mark.asyncio
async def test_critic_provider_failure_keeps_assessor_severity_and_continues_lookups():
    repository, logger = FakeRepository(), CapturedLogger()

    class ToolRunner:
        is_available = True

        def __init__(self):
            self.calls = []

        def supports_tool(self, name):
            return name in {"lookup_support_resources", "lookup_legal_info"}

        async def analyze(self, **kwargs):
            self.calls.append(kwargs)
            return analysis()

    class SupportLookup:
        def __init__(self):
            self.calls = []

        def lookup(self, category, context):
            self.calls.append(category)
            return SimpleNamespace(status="empty"), []

        def take_materialized_cards(self, resource_ids):
            return []

    class LegalLookup:
        def __init__(self):
            self.calls = []

        def lookup(self, args, context):
            self.calls.append(args)
            return SimpleNamespace(status="empty")

        def take_materialized_results(self):
            return []

    runner, support_lookup, legal_lookup = ToolRunner(), SupportLookup(), LegalLookup()
    await make_job(
        repository,
        FakeClassifier(),
        MockSeverityAssessor([assessment("high")]),
        MockIncidentAnalysisReviewer(failure=True, provider_failure=True),
        MockIncidentAnalysisReviser(),
        logger,
        tool_runner=runner,
        support_resource_lookup=support_lookup,
        legal_info_lookup=legal_lookup,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "high"
    assert saved[2]["escalate"] is True
    assert runner.calls and support_lookup.calls and legal_lookup.calls
    assert saved[2]["severity_review_trace"] == [{
        "stage": "critic",
        "reason_code": "critic_unavailable",
    }]
    assert "stage=critic reason_code=critic_unavailable" in logger.text
    assert "factor_values=" in logger.text
    assert PRIVATE not in logger.text and REDACTED not in logger.text


@pytest.mark.asyncio
async def test_reviser_invalid_reply_keeps_assessor_severity_instead_of_failing():
    repository, logger = FakeRepository(), CapturedLogger()
    await make_job(
        repository,
        FakeClassifier(),
        MockSeverityAssessor([assessment("unknown")]),
        MockIncidentAnalysisReviewer([critique("severity_too_low", {"physical_contact": "yes"})]),
        MockIncidentAnalysisReviser(failure=True, provider_failure=False),
        logger,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "unknown"
    assert saved[2]["severity_review_trace"] == [{"stage": "reviser", "reason_code": "critic_unavailable"}]
    assert not any(call[0] == "fail" for call in repository.calls)


def test_reviser_prompt_states_the_full_output_contract():
    prompt = INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT
    assert "severity-reviser-v3" in prompt
    for required in ("value (yes, no, or unknown)", "evidence_note", "never a string",
                     "Close factors before severity", "exactly one sentence"):
        assert required in prompt
    assert len(INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION) <= 64  # report_analyses.prompt_version


@pytest.mark.asyncio
@pytest.mark.parametrize("policy", ["human_review", "classifier_severity"])
async def test_assessor_failure_policy(policy):
    repository, logger = FakeRepository(), CapturedLogger()
    reviewer = MockIncidentAnalysisReviewer([critique()])
    await make_job(
        repository,
        FakeClassifier(analysis(severity="medium", red_flags=["weapon"])),
        MockSeverityAssessor(failure=True),
        reviewer,
        MockIncidentAnalysisReviser(),
        logger,
        assessor_failure_policy=policy,
    )(REPORT_ID, "lk", "western")

    if policy == "human_review":
        fails = [call for call in repository.calls if call[0] == "fail"]
        # The classifier already flagged a weapon: the case keeps high priority.
        assert len(fails) == 1 and fails[0][1][-1] == "high"
        assert "code=analysis_failed priority=high" in logger.text
    else:
        saved = completion(repository)
        assert saved[1][4].severity == "medium"
        assert saved[2]["escalate"] is True and saved[2]["reason"] == "red_flag"
        assert reviewer.calls == []
        assert "reason_code=assessor_unavailable_classifier_severity" in logger.text
    assert PRIVATE not in logger.text and REDACTED not in logger.text


@pytest.mark.asyncio
@pytest.mark.parametrize(("classifier_output", "priority"), [
    (analysis(severity="medium", red_flags=[]), "standard"),
    (analysis(severity="high", red_flags=[]), "high"),
])
async def test_failed_analysis_case_priority_follows_the_classifier(classifier_output, priority):
    repository, logger = FakeRepository(), CapturedLogger()
    await make_job(
        repository,
        FakeClassifier(classifier_output),
        MockSeverityAssessor(failure=True),
        MockIncidentAnalysisReviewer([critique()]),
        MockIncidentAnalysisReviser(),
        logger,
    )(REPORT_ID, "lk", "western")

    fails = [call for call in repository.calls if call[0] == "fail"]
    assert len(fails) == 1 and fails[0][1][-1] == priority


@pytest.mark.asyncio
async def test_classifier_failure_opens_a_standard_priority_case():
    repository, logger = FakeRepository(), CapturedLogger()
    await make_job(
        repository,
        FakeClassifier(failure=True),
        MockSeverityAssessor(),
        MockIncidentAnalysisReviewer(),
        MockIncidentAnalysisReviser(),
        logger,
    )(REPORT_ID, "lk", "western")

    fails = [call for call in repository.calls if call[0] == "fail"]
    assert len(fails) == 1 and fails[0][1][-1] == "standard"


def test_assessor_failure_policy_rejects_unknown_values():
    with pytest.raises(ValueError):
        make_job(FakeRepository(), FakeClassifier(), MockSeverityAssessor(), MockIncidentAnalysisReviewer(),
                 MockIncidentAnalysisReviser(), CapturedLogger(), assessor_failure_policy="ignore")


@pytest.mark.asyncio
@pytest.mark.parametrize("retry", [False, True])
async def test_assessor_schema_retry_sends_a_reminder_at_the_configured_temperature(monkeypatch, retry):
    adapter = GroqSeverityAssessor(Settings(
        _env_file=None, report_severity_schema_retry=retry, report_severity_schema_retry_temperature=0.4,
    ))
    flat = json.dumps({**assessment("medium"), "factors": {
        name: "unknown" for name in assessment()["factors"]}})
    replies = [flat, json.dumps(assessment("medium"))]
    sent = []

    async def fake_post(path, timeout, operation, **kwargs):
        sent.append(kwargs["json"])
        return {"choices": [{"finish_reason": "stop", "message": {"content": replies[len(sent) - 1]}}]}

    monkeypatch.setattr(adapter, "_post", fake_post)
    if not retry:
        with pytest.raises(ProviderAdapterError):
            await adapter.assess(report_text=REDACTED, incident_type="stalking", red_flags=[])
        assert len(sent) == 1
        return
    result = await adapter.assess(report_text=REDACTED, incident_type="stalking", red_flags=[])
    assert result.severity == "medium"
    assert [body["temperature"] for body in sent] == [0, 0.4]
    assert sent[1]["messages"][:2] == sent[0]["messages"]
    assert "did not match the required JSON" in sent[1]["messages"][2]["content"]
    assert flat not in json.dumps(sent[1])  # the rejected reply is never sent back


@pytest.mark.asyncio
async def test_reviser_provider_failure_keeps_assessor_severity_and_persists_reason():
    repository, logger = FakeRepository(), CapturedLogger()
    await make_job(
        repository,
        FakeClassifier(),
        MockSeverityAssessor([assessment("medium")]),
        MockIncidentAnalysisReviewer([
            critique("severity_too_low", WEAPON),
        ]),
        MockIncidentAnalysisReviser(failure=True, provider_failure=True),
        logger,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert saved[2]["severity_review_trace"] == [{
        "stage": "reviser",
        "reason_code": "critic_unavailable",
    }]
    assert "stage=reviser reason_code=critic_unavailable" in logger.text


@pytest.mark.asyncio
async def test_post_revision_critic_provider_failure_restores_assessor_severity():
    repository, logger = FakeRepository(), CapturedLogger()

    class CriticFailsAfterRevision:
        def __init__(self):
            self.calls = 0

        async def review(self, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return IncidentAnalysisReview.model_validate(
                    critique("severity_too_low", {"weapon_involved": "yes"}),
                )
            raise AnalysisReviewError(provider_error=True)

    await make_job(
        repository,
        FakeClassifier(),
        MockSeverityAssessor([assessment("medium")]),
        CriticFailsAfterRevision(),
        MockIncidentAnalysisReviser([assessment("high", factor_values=WEAPON)]),
        logger,
    )(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "medium"
    assert saved[2]["severity_review_trace"] == [{
        "stage": "critic_after_revision",
        "reason_code": "critic_unavailable",
    }]
    assert "stage=critic_after_revision reason_code=critic_unavailable" in logger.text


def test_case_reason_schema_matches_escalation_contract():
    assert TypeAdapter(ReportCaseReason).validate_python("high_severity") == "high_severity"
    assert INCIDENT_ANALYSIS_REVIEW_PROMPT_VERSION == "severity-critic-v2"


# --- Deterministic gates on the critic and reviser (critic-v2 / reviser-v3) ---


def _gate_job(repository, logger, *, initial, critiques, revisions):
    reviewer = MockIncidentAnalysisReviewer(critiques)
    reviser = MockIncidentAnalysisReviser(revisions)
    job = make_job(
        repository, FakeClassifier(analysis()), MockSeverityAssessor([initial]),
        reviewer, reviser, logger,
    )
    return job, reviewer, reviser


@pytest.mark.asyncio
@pytest.mark.parametrize(("initial", "challenge"), [
    # unknown_01: every factor unknown, critic disputes nothing.
    (assessment("unknown"), critique("factors_inconsistent", {
        name: "unknown" for name in ("physical_contact", "threat_made", "injury")})),
    # The critic repeats the assessor's facts, and the rubric supports medium.
    (assessment("medium", factor_values={"victim_feels_unsafe": "yes"}),
     critique("severity_too_low", {"victim_feels_unsafe": "yes"})),
    # too_high on a severity the factors require.
    (assessment("high", factor_values=WEAPON), critique("severity_too_high", WEAPON)),
])
async def test_ungrounded_challenge_is_discarded_without_calling_the_reviser(initial, challenge):
    repository, logger = FakeRepository(), CapturedLogger()
    job, reviewer, reviser = _gate_job(
        repository, logger, initial=initial, critiques=[challenge], revisions=[assessment("high")],
    )
    await job(REPORT_ID, "lk", "western")

    assert completion(repository)[1][4].severity == initial["severity"]
    assert reviser.calls == [] and len(reviewer.calls) == 1
    assert "stage=critic reason_code=challenge_ungrounded" in logger.text


@pytest.mark.asyncio
async def test_grounded_challenge_from_a_missed_factor_still_corrects_severity():
    repository, logger = FakeRepository(), CapturedLogger()
    job, reviewer, reviser = _gate_job(
        repository, logger,
        initial=assessment("medium", factor_values={"victim_feels_unsafe": "yes"}),
        critiques=[critique("severity_too_low", {"threat_made": "yes"}), critique()],
        revisions=[assessment("high", factor_values={"threat_made": "yes", "victim_feels_unsafe": "yes"})],
    )
    await job(REPORT_ID, "lk", "western")

    saved = completion(repository)
    assert saved[1][4].severity == "high" and saved[2]["escalate"] is True
    assert len(reviser.calls) == 1 and len(reviewer.calls) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("revision", [
    # borderline_touch_01: contact supports medium, the reviser jumped to high.
    assessment("high", factor_values={"physical_contact": "yes"}),
    # Does not move in the direction the critic asked for.
    assessment("unknown", factor_values={"physical_contact": "yes"}),
    # Severity its own factors cannot support.
    assessment("high"),
])
async def test_revision_that_overshoots_or_contradicts_the_challenge_is_rejected(revision):
    repository, logger = FakeRepository(), CapturedLogger()
    job, reviewer, reviser = _gate_job(
        repository, logger,
        initial=assessment("unknown"),
        critiques=[critique("severity_too_low", {"physical_contact": "yes"}), critique()],
        revisions=[revision],
    )
    await job(REPORT_ID, "lk", "western")

    assert completion(repository)[1][4].severity == "unknown"
    assert len(reviewer.calls) == 1  # no confirmation call for a rejected revision
    assert "stage=reviser reason_code=revision_rejected" in logger.text


@pytest.mark.asyncio
async def test_revision_the_critic_does_not_confirm_is_not_used():
    repository, logger = FakeRepository(), CapturedLogger()
    job, reviewer, reviser = _gate_job(
        repository, logger,
        initial=assessment("low", factor_values={"physical_contact": "no"}),
        critiques=[
            critique("severity_too_low", {"repetition_or_persistence": "yes"}),
            critique("severity_too_low", {"threat_made": "yes"}),
        ],
        revisions=[assessment("medium", factor_values={"repetition_or_persistence": "yes"})],
    )
    await job(REPORT_ID, "lk", "western")

    assert completion(repository)[1][4].severity == "low"
    assert "stage=critic_after_revision reason_code=revision_unconfirmed" in logger.text


@pytest.mark.asyncio
async def test_contact_can_justify_high_when_starting_from_medium():
    # Rape and groping reports carry only physical_contact; from medium the
    # critic may still argue assault, which the factors cannot express.
    repository, logger = FakeRepository(), CapturedLogger()
    contact = {"physical_contact": "yes"}
    job, reviewer, reviser = _gate_job(
        repository, logger,
        initial=assessment("medium", factor_values=contact),
        critiques=[critique("severity_too_low", contact), critique()],
        revisions=[assessment("high", factor_values=contact)],
    )
    await job(REPORT_ID, "lk", "western")

    assert completion(repository)[1][4].severity == "high"
    assert len(reviser.calls) == 1


@pytest.mark.asyncio
async def test_confirmation_quibble_that_cannot_move_severity_does_not_undo_a_fix():
    repository, logger = FakeRepository(), CapturedLogger()
    job, reviewer, reviser = _gate_job(
        repository, logger,
        initial=assessment("medium", factor_values={"physical_contact": "yes"}),
        critiques=[
            critique("severity_too_low", {"injury": "yes"}),
            critique("factors_inconsistent", {"victim_feels_unsafe": "no"}),
        ],
        revisions=[assessment("high", factor_values={"physical_contact": "yes", "injury": "yes",
                                                     "victim_feels_unsafe": "yes"})],
    )
    await job(REPORT_ID, "lk", "western")

    assert completion(repository)[1][4].severity == "high"
    assert "revision_unconfirmed" not in logger.text
