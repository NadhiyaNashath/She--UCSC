"""Tap details reach the incident analysis, and a re-run only adds information."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from app.agents.incident_analysis.schemas import REPORTER_CONTEXT_RULE, ReporterContext
from app.agents.incident_analysis.severity_assessor import SEVERITY_ASSESSOR_SYSTEM_PROMPT
from app.modules.reports.analysis_review import (
    INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT,
    INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT,
    MockIncidentAnalysisReviewer,
    MockIncidentAnalysisReviser,
    SeverityReviewContext,
    _critic_payload,
)
from app.modules.reports.provider_tools import INCIDENT_ANALYSIS_SYSTEM_PROMPT, GroqIncidentAnalysisClassifier
from app.modules.reports.repository import PreviousAnalysis, ReportAnalysisRepository
from app.agents.incident_analysis.severity_assessor import MockSeverityAssessor
from test_reporting_incident_analysis_classifier import ENGLISH, OUTPUT, SOURCE, _chat, _settings
from test_reporting_incident_analysis_review import (
    REPORT_ID, CapturedLogger, FakeClassifier, FakeRepository, analysis, assessment, completion, critique,
    make_job,
)

MIGRATION = Path(__file__).parents[1] / "app/db/migrations/017_tap_details_reanalysis.sql"


class RerunRepository(FakeRepository):
    def __init__(self, *, tap_details=None, previous=None, restored=True):
        super().__init__()
        self.report.tap_details = tap_details
        self.report.previous = None if previous is None else PreviousAnalysis.model_validate(previous)
        self.restored = restored

    def restore_report_analysis(self, *args):
        self.calls.append(("restore", args))
        return self.restored


def run(repository, *, classifier=None, assessor=None, reviewer=None, logger=None):
    return make_job(
        repository,
        classifier or FakeClassifier(analysis(severity="medium")),
        assessor or MockSeverityAssessor([assessment("medium")]),
        reviewer or MockIncidentAnalysisReviewer([critique()]),
        MockIncidentAnalysisReviser(),
        logger or CapturedLogger(),
    )(REPORT_ID, "lk", "western")


def test_uninformative_answers_are_dropped():
    context = ReporterContext.from_tap_details(
        {"lighting": "dark", "crowd": "prefer_not_to_say", "setting": "unknown", "transport": "bus"})
    assert context.as_payload() == {"lighting": "dark", "transport": "bus"}
    assert ReporterContext.from_tap_details({"crowd": "unknown", "lighting": "prefer_not_to_say"}) is None
    assert ReporterContext.from_tap_details({"lighting": "pitch_black"}) is None
    assert ReporterContext.from_tap_details(None) is None


def test_every_stage_prompt_states_the_context_is_not_evidence():
    for prompt in (INCIDENT_ANALYSIS_SYSTEM_PROMPT, SEVERITY_ASSESSOR_SYSTEM_PROMPT,
                   INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT, INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT):
        assert REPORTER_CONTEXT_RULE in prompt
    assert "Darkness or being alone does not make an incident more severe" in REPORTER_CONTEXT_RULE


@pytest.mark.asyncio
async def test_tap_details_reach_the_classifier_assessor_and_critic():
    repository = RerunRepository(tap_details={"lighting": "dark", "crowd": "alone", "setting": "unknown"})
    classifier, assessor = FakeClassifier(analysis(severity="medium")), MockSeverityAssessor([assessment("medium")])
    reviewer = MockIncidentAnalysisReviewer([critique()])
    logger = CapturedLogger()
    await run(repository, classifier=classifier, assessor=assessor, reviewer=reviewer, logger=logger)

    expected = ReporterContext(lighting="dark", crowd="alone")
    assert classifier.calls[0]["reporter_context"] == expected
    assert assessor.calls[0]["reporter_context"] == expected
    assert reviewer.calls[0]["reporter_context"] == expected
    assert "reporter_context_fields=crowd,lighting" in logger.text
    assert "dark" not in logger.text  # field names only, never the answers


@pytest.mark.asyncio
async def test_without_tap_details_no_stage_receives_the_field():
    repository = RerunRepository()
    classifier, assessor = FakeClassifier(analysis(severity="medium")), MockSeverityAssessor([assessment("medium")])
    await run(repository, classifier=classifier, assessor=assessor)
    assert "reporter_context" not in classifier.calls[0]
    assert "reporter_context" not in assessor.calls[0]


@pytest.mark.asyncio
async def test_groq_classifier_sends_context_only_when_present():
    bodies = []

    def provider(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json=_chat(json.dumps(OUTPUT)))

    classifier = GroqIncidentAnalysisClassifier(_settings(), transport=httpx.MockTransport(provider))
    common = {"english_text": ENGLISH, "redacted_source_text": SOURCE, "subject": "me", "time_period": "night"}
    await classifier.classify(**common)
    await classifier.classify(**common, reporter_context=ReporterContext(setting="public_transport"))
    without, with_context = (json.loads(body["messages"][1]["content"]) for body in bodies)
    assert "reporter_context" not in without
    assert with_context["reporter_context"] == {"setting": "public_transport"}


def test_critic_payload_carries_the_same_context():
    plain = SeverityReviewContext(report_text="Fictional.", incident_type="stalking", red_flags=[])
    assert "reporter_context" not in _critic_payload(plain, [])
    with_context = plain.model_copy(update={"reporter_context": ReporterContext(crowd="alone")})
    assert _critic_payload(with_context, [])["reporter_context"] == {"crowd": "alone"}


@pytest.mark.asyncio
async def test_rerun_never_lowers_severity_or_drops_red_flags_or_escalation():
    repository = RerunRepository(
        tap_details={"lighting": "dark"},
        previous={"incident_type": "threat", "severity": "high", "red_flags": ["weapon"]},
    )
    logger = CapturedLogger()
    await run(repository, classifier=FakeClassifier(analysis(severity="medium", incident_type="stalking")),
              logger=logger)

    saved = completion(repository)
    final = saved[1][4]
    assert final.severity == "high" and final.red_flags == ["weapon"]
    assert final.incident_type == "threat"  # classifier variance cannot flip the type on a re-run
    assert saved[2]["escalate"] is True and saved[2]["priority"] == "high"
    assert "incident_analysis_rerun_merge" in logger.text and "severity=high->high" in logger.text


@pytest.mark.asyncio
async def test_rerun_can_raise_severity_and_resolve_an_unknown_type():
    repository = RerunRepository(
        tap_details={"setting": "public_transport"},
        previous={"incident_type": "unknown", "severity": "low", "red_flags": []},
    )
    await run(repository, classifier=FakeClassifier(analysis(severity="medium", incident_type="stalking")))
    final = completion(repository)[1][4]
    assert final.severity == "medium" and final.incident_type == "stalking"


@pytest.mark.asyncio
async def test_failed_rerun_restores_the_previous_result():
    repository = RerunRepository(previous={"incident_type": "threat", "severity": "high", "red_flags": []})
    logger = CapturedLogger()
    await run(repository, classifier=FakeClassifier(failure=True), logger=logger)

    assert any(call[0] == "restore" for call in repository.calls)
    assert not any(call[0] in ("fail", "complete") for call in repository.calls)
    assert "incident_analysis_rerun_failed_restored" in logger.text


@pytest.mark.asyncio
async def test_failed_rerun_without_a_result_to_restore_fails_closed():
    repository = RerunRepository(previous={"incident_type": "threat", "severity": "high", "red_flags": []},
                                 restored=False)
    await run(repository, classifier=FakeClassifier(failure=True))
    assert [call[0] for call in repository.calls if call[0] in ("restore", "fail")] == ["restore", "fail"]


@pytest.mark.asyncio
async def test_first_run_failure_does_not_try_to_restore():
    repository = RerunRepository()
    await run(repository, classifier=FakeClassifier(failure=True))
    assert not any(call[0] == "restore" for call in repository.calls)
    assert any(call[0] == "fail" for call in repository.calls)


class _Db:
    def __init__(self, data):
        self.data, self.calls = list(data), []

    def rpc(self, name, args):
        self.calls.append(("rpc", name, dict(args)))
        return self

    def table(self, name):
        self.calls.append(("table", name))
        return self

    def __getattr__(self, name):
        if name not in {"select", "eq", "order", "limit"}:
            raise AttributeError(name)
        return lambda *args, **kwargs: self

    def execute(self):
        item = self.data.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(data=item)


def test_restore_rpc_arguments_match_the_migration():
    database = _Db([{"restored": True}])
    assert ReportAnalysisRepository(client=database).restore_report_analysis(
        REPORT_ID, "lk", "western", REPORT_ID) is True
    match = re.search(r"function public\.restore_report_analysis\((.*?)\)\s*returns", MIGRATION.read_text(), re.S)
    declared = set(re.findall(r"\b(p_\w+)\s+", match.group(1)))
    [(_, name, args)] = [call for call in database.calls if call[0] == "rpc"]
    assert name == "restore_report_analysis" and set(args) == declared


def test_previous_result_is_read_only_for_a_rerun_of_a_completed_analysis():
    report = [{"status": "received", "english_text": "Fictional.", "redacted_source_text": "Fictional.",
               "subject": "me", "time_period": "night", "language": "en"}]
    rerun = [{"analysis_round": 2, "previous_state": "completed", "incident_type": "threat",
              "severity": "high", "red_flags": ["weapon"]}]
    after_failure = [{**rerun[0], "previous_state": "failed"}]
    repository = ReportAnalysisRepository(client=_Db([report, [], rerun]))
    assert repository.get_report_analysis_input(REPORT_ID, "lk", "western").previous.severity == "high"
    repository = ReportAnalysisRepository(client=_Db([report, [], after_failure]))
    assert repository.get_report_analysis_input(REPORT_ID, "lk", "western").previous is None


def test_missing_017_columns_do_not_break_the_analysis_input():
    report = [{"status": "received", "english_text": "Fictional.", "redacted_source_text": "Fictional.",
               "subject": "me", "time_period": "night", "language": "en"}]
    repository = ReportAnalysisRepository(client=_Db([report, RuntimeError("no table"), RuntimeError("no column")]))
    loaded = repository.get_report_analysis_input(REPORT_ID, "lk", "western")
    assert loaded.tap_details is None and loaded.previous is None


def test_migration_caps_reruns_and_never_lowers_case_priority():
    sql = MIGRATION.read_text()
    assert "a.analysis_round < 3" in sql
    assert "where public.report_cases.priority = 'standard' and excluded.priority = 'high'" in sql
    assert "delete from public.report_cases" not in sql
