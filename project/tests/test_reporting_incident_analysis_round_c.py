"""Round C analysis orchestration tests; all persistence and classifiers are mocked."""

import asyncio
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest

from app.agents.incident_analysis import job as job_module
from app.agents.incident_analysis.job import IncidentAnalysisJob
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.modules.reports.analysis_review import (
    INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION,
    MockIncidentAnalysisReviewer,
    MockIncidentAnalysisReviser,
)
from app.modules.reports.cleanup import run_stale_analysis_sweep
from app.modules.reports.repository import ReportAnalysisRepository, ReportRepositoryError
from app.shared.schemas.reporting import ReportScope
from severity_support import default_severity_assessor

REPORT_ID = UUID("00000000-0000-4000-8000-000000000032")
TOKEN = UUID("00000000-0000-4000-8000-000000000033")
SCOPE = ReportScope(country="lk", region="western")
PRIVATE = "fictional narrative 0770000000 6.12345 80.12345"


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


def analysis(**changes):
    return IncidentAnalysisOutput.model_validate({
        "incident_type": "physical_harassment",
        "severity": "low",
        "confidence": 0.75,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "A fictional incident was described.",
        **changes,
    })


def approved_reviewer():
    return MockIncidentAnalysisReviewer([{
        "reason_code": "agree", "factor_values": {"physical_contact": "no"},
    }])


def make_job(repository, classifier, logger):
    return IncidentAnalysisJob(
        repository,
        classifier,
        approved_reviewer(),
        MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor(
            getattr(getattr(classifier, "result", None), "severity", "low"),
        ),
        model_id="configured-model",
        logger=logger,
    )


class FakeAnalysisRepository:
    def __init__(self, *, start_error=None):
        self.start_error = start_error
        self.input = SimpleNamespace(
            english_text=PRIVATE,
            redacted_source_text="Fictional narrative [PHONE_1].",
            subject="me",
            time_period="morning",
        )
        self.calls = []
        self.references = []

    def start_report_analysis(self, report_id, country, region):
        self.calls.append(("start", report_id, country, region))
        if self.start_error:
            raise self.start_error
        return SimpleNamespace(state="pending", generation_token=TOKEN)

    def get_report_analysis_input(self, report_id, country, region):
        self.calls.append(("read", report_id, country, region))
        return self.input

    def complete_report_analysis(self, *args, **kwargs):
        self.calls.append(("complete", args, kwargs))
        return {"escalated": kwargs["escalate"]}

    def fail_report_analysis(self, *args):
        self.calls.append(("fail", args))
        return {"escalated": True}

    def find_stale_pending_analyses(self):
        self.calls.append(("stale",))
        return self.references


class FakeClassifier:
    def __init__(self, result=None, error=None):
        self.result = result if result is not None else analysis()
        self.error = error
        self.calls = []

    async def classify(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


@pytest.mark.asyncio
async def test_job_completes_escalated_analysis_with_exact_classifier_inputs():
    repository = FakeAnalysisRepository()
    classifier = FakeClassifier(analysis(red_flags=["weapon"]))
    logger = CapturedLogger()
    await make_job(repository, classifier, logger)(REPORT_ID, SCOPE.country, SCOPE.region)

    assert classifier.calls == [{
        "english_text": PRIVATE,
        "redacted_source_text": "Fictional narrative [PHONE_1].",
        "subject": "me",
        "time_period": "morning",
    }]
    complete = next(call for call in repository.calls if call[0] == "complete")
    assert complete[1][:4] == (REPORT_ID, "lk", "western", TOKEN)
    assert complete[1][4].severity == "low"
    assert complete[2] == {
        "escalate": True,
        "priority": "high",
        "reason": "red_flag",
        "prompt_version": INCIDENT_ANALYSIS_PIPELINE_PROMPT_VERSION,
        "model_id": "configured-model",
        "severity_review_trace": [],
    }
    assert not any(call[0] == "fail" for call in repository.calls)
    assert PRIVATE not in logger.text
    assert "report_id=00000000-0000-4000-8000-000000000032" in logger.text


@pytest.mark.asyncio
async def test_job_failure_calls_fail_and_logs_only_fixed_diagnostics():
    repository = FakeAnalysisRepository()
    classifier = FakeClassifier(error=RuntimeError(PRIVATE))
    logger = CapturedLogger()
    await make_job(repository, classifier, logger)(REPORT_ID, SCOPE.country, SCOPE.region)
    assert any(call[0] == "fail" and call[1] == (REPORT_ID, "lk", "western", TOKEN, "standard")
               for call in repository.calls)
    assert "incident_analysis_job_failed" in logger.text
    assert "code=analysis_failed" in logger.text
    assert PRIVATE not in logger.text


@pytest.mark.asyncio
async def test_job_timeout_marks_analysis_failed(monkeypatch):
    repository = FakeAnalysisRepository()
    logger = CapturedLogger()

    class SlowClassifier:
        async def classify(self, **kwargs):
            await asyncio.sleep(0.1)

    monkeypatch.setattr(job_module, "ANALYSIS_TIMEOUT_SECONDS", 0.001)
    await make_job(repository, SlowClassifier(), logger)(REPORT_ID, SCOPE.country, SCOPE.region)
    assert any(call[0] == "fail" for call in repository.calls)
    assert "code=analysis_timeout" in logger.text
    assert PRIVATE not in logger.text


@pytest.mark.asyncio
async def test_withdrawn_report_stops_without_classification_or_logging():
    repository = FakeAnalysisRepository(start_error=ReportRepositoryError("report_withdrawn"))
    classifier = FakeClassifier()
    logger = CapturedLogger()
    await make_job(repository, classifier, logger)(REPORT_ID, SCOPE.country, SCOPE.region)
    assert classifier.calls == []
    assert not any(call[0] in {"fail", "complete"} for call in repository.calls)
    assert not logger.messages


@pytest.mark.asyncio
async def test_sweep_retries_only_references_returned_as_stale():
    repository = FakeAnalysisRepository()
    repository.references = [SimpleNamespace(report_id=REPORT_ID, country="lk", region="western")]
    calls = []

    async def runner(*args):
        calls.append(args)

    await run_stale_analysis_sweep(repository=repository, job_runner=runner)
    assert repository.calls == [("stale",)]
    assert calls == [(REPORT_ID, "lk", "western")]


class RecordingDb:
    def __init__(self, data):
        self.data = data
        self.calls = []
        self.current_table = None

    def rpc(self, name, args):
        self.calls.append(("rpc", name, dict(args)))
        return self

    def table(self, name):
        self.current_table = name
        self.calls.append(("table", name))
        return self

    def __getattr__(self, name):
        if name not in {"select", "eq", "lte", "order", "limit"}:
            raise AttributeError(name)

        def record(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return self

        return record

    def execute(self):
        return SimpleNamespace(data=self.data.pop(0))


def test_repository_uses_migration_rpc_arguments_and_reads_only_analysis_fields():
    database = RecordingDb([
        {"state": "pending", "generation_token": str(TOKEN)},
        [{
            "status": "received",
            "english_text": PRIVATE,
            "redacted_source_text": "Fictional [PHONE_1].",
            "subject": "me",
            "time_period": "morning",
            "language": "si",
        }],
        # Tap details, oldest first: the later answer for a field wins.
        [{"payload": {"lighting": "dark", "crowd": "alone"}}, {"payload": {"lighting": "dim"}}],
        [{"analysis_round": 1, "previous_state": None, "incident_type": None, "severity": None, "red_flags": []}],
        [],  # no follow-up answers
        {"escalated": True},
        {"escalated": True},
    ])
    repository = ReportAnalysisRepository(client=database)
    claim = repository.start_report_analysis(REPORT_ID, "lk", "western")
    assert claim.generation_token == TOKEN
    report = repository.get_report_analysis_input(REPORT_ID, "lk", "western")
    output = analysis(red_flags=["weapon"])
    repository.complete_report_analysis(
        REPORT_ID, "lk", "western", TOKEN, output, escalate=True, priority="high",
        reason="red_flag", prompt_version="analysis-v2", model_id="configured-model",
    )
    repository.fail_report_analysis(REPORT_ID, "lk", "western", TOKEN)

    select_calls = [call for call in database.calls if call[0] == "select"]
    assert select_calls == [
        ("select", ("status,english_text,redacted_source_text,subject,time_period,language",), {}),
        ("select", ("payload,created_at",), {}),
        ("select", ("analysis_round,previous_state,incident_type,severity,red_flags",), {}),
        # Follow-up answers (migration 022): none queued here, so the read yields nothing.
        ("select", ("question_set_id,payload",), {}),
    ]
    assert report.subject == "me" and report.time_period == "morning"
    assert report.tap_details == {"lighting": "dim", "crowd": "alone"}
    assert report.previous is None  # first run
    sql = (Path(__file__).parents[1] / "app/db/migrations/006_incident_analysis.sql").read_text()
    trace_sql = (
        Path(__file__).parents[1]
        / "app/db/migrations/015_incident_analysis_severity_trace.sql"
    ).read_text()
    expected_names = {
        "start_report_analysis": {"p_report_id", "p_country", "p_region"},
        "complete_report_analysis_with_trace": {
            "p_report_id", "p_country", "p_region", "p_generation_token", "p_incident_type",
            "p_severity", "p_confidence", "p_red_flags", "p_missing_details", "p_summary_en",
            "p_prompt_version", "p_model_id", "p_escalate", "p_priority", "p_reason",
            "p_severity_review_trace",
        },
        "fail_report_analysis": {"p_report_id", "p_country", "p_region", "p_generation_token"},
    }
    for function, expected in expected_names.items():
        function_sql = trace_sql if function.endswith("_with_trace") else sql
        match = re.search(
            r"function public\." + function + r"\((.*?)\)\s*returns",
            function_sql,
            re.S,
        )
        assert match
        declared = set(re.findall(r"\b(p_\w+)\s+", match.group(1)))
        args = next(call[2] for call in database.calls if call[:2] == ("rpc", function))
        assert declared == expected == set(args)


class _MissingFunctionDb(RecordingDb):
    """Rejects the 016 RPC as PostgREST does before the migration is applied."""

    def rpc(self, name, args):
        if name == "fail_report_analysis_with_priority":
            from postgrest.exceptions import APIError
            self.calls.append(("rpc", name, dict(args)))
            raise APIError({"code": "PGRST202", "message": "function not found"})
        return super().rpc(name, args)


def test_high_priority_failure_uses_the_016_rpc_with_its_declared_arguments():
    database = RecordingDb([{"escalated": True}])
    ReportAnalysisRepository(client=database).fail_report_analysis(
        REPORT_ID, "lk", "western", TOKEN, "high",
    )
    sql = (
        Path(__file__).parents[1]
        / "app/db/migrations/016_fail_report_analysis_priority.sql"
    ).read_text()
    match = re.search(
        r"function public\.fail_report_analysis_with_priority\((.*?)\)\s*returns", sql, re.S,
    )
    assert match
    declared = set(re.findall(r"\b(p_\w+)\s+", match.group(1)))
    [(kind, name, args)] = database.calls
    assert (kind, name) == ("rpc", "fail_report_analysis_with_priority")
    assert declared == set(args) and args["p_priority"] == "high"


def test_high_priority_failure_falls_back_when_016_is_not_applied():
    database = _MissingFunctionDb([{"escalated": True}])
    ReportAnalysisRepository(client=database).fail_report_analysis(
        REPORT_ID, "lk", "western", TOKEN, "high",
    )
    assert [call[1] for call in database.calls] == [
        "fail_report_analysis_with_priority", "fail_report_analysis",
    ]


def test_failure_priority_rejects_unknown_values():
    with pytest.raises(ReportRepositoryError):
        ReportAnalysisRepository(client=RecordingDb([])).fail_report_analysis(
            REPORT_ID, "lk", "western", TOKEN, "urgent",
        )


def test_stale_query_filters_pending_rows_older_than_five_minutes():
    database = RecordingDb([[]])
    ReportAnalysisRepository(client=database).find_stale_pending_analyses()
    assert ("eq", ("state", "pending"), {}) in database.calls
    cutoff_call = next(call for call in database.calls if call[0] == "lte")
    assert cutoff_call[1][0] == "created_at"
    assert cutoff_call[1][1]
    assert ("limit", (100,), {}) in database.calls


def test_stale_query_skips_withdrawn_reports_and_returns_plain_references():
    row = {"report_id": str(REPORT_ID), "country": "lk", "region": "western", "reports": {"status": "received"}}
    database = RecordingDb([[row]])
    stale = ReportAnalysisRepository(client=database).find_stale_pending_analyses()
    select_call = next(call for call in database.calls if call[0] == "select")
    assert "reports!inner(status)" in select_call[1][0]
    assert ("eq", ("reports.status", "received"), {}) in database.calls
    assert [str(item.report_id) for item in stale] == [str(REPORT_ID)]
    assert stale[0].country == "lk" and stale[0].region == "western"
