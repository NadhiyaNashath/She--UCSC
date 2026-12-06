"""Owner C: the live report pipeline (report_pipeline.run_report_graph) end to end, offline.

The real analysis job and the real Integrity checks run inside the real report graph; only the
model providers, the report history and the database are fakes. Each test checks what is saved.
"""

from datetime import UTC, date, datetime
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest

from app.agents.incident_analysis.severity_assessor import MockSeverityAssessor
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.missing_information import ReportInformation
from app.agents.orchestrator import report_pipeline
from app.agents.orchestrator.report_pipeline import run_report_graph
from app.modules.reports.analysis_review import MockIncidentAnalysisReviewer, MockIncidentAnalysisReviser
from app.modules.reports.repository import AnalysisStartResult, ReportAnalysisInput, ReportRepositoryError
from test_incident_analysis_node import SequenceClassifier
from test_reporting_incident_analysis_review import CapturedLogger, analysis, assessment, make_job

REPORT_ID = UUID("00000000-0000-4000-8000-0000000000a1")
TOKEN = UUID("00000000-0000-4000-8000-0000000000b1")
ENGLISH = "Fictional: a man followed me from the bus stop to my lane."
SOURCE = "Fictional source text: a man followed me from the bus stop."
SUMMARY = "A fictional following incident was described."


class FakeReportDb:
    """Stands in for ReportAnalysisRepository and records every call."""

    def __init__(self, *, previous=None, state="pending", read_error=None, complete_error=None, restored=True,
                 trace_error=None):
        self.calls = []
        self.state, self.read_error, self.complete_error, self.restored = state, read_error, complete_error, restored
        self.trace_error = trace_error
        self.input = ReportAnalysisInput.model_validate({
            "english_text": ENGLISH, "redacted_source_text": SOURCE, "subject": "me",
            "time_period": "evening", "language": "en", "previous": previous})

    def start_report_analysis(self, report_id, country, region):
        self.calls.append(("start",))
        return AnalysisStartResult.model_validate({"state": self.state, "generation_token": str(TOKEN)})

    def get_report_analysis_input(self, report_id, country, region):
        self.calls.append(("read",))
        if self.read_error:
            raise ReportRepositoryError(self.read_error)
        return self.input

    def complete_report_analysis(self, report_id, country, region, generation_token, analysis, **kwargs):
        self.calls.append(("complete", generation_token, analysis, kwargs))
        if self.complete_error:
            raise ReportRepositoryError(self.complete_error)
        return {"escalated": kwargs["escalate"]}

    def save_report_analysis_references(self, *args, **kwargs):
        self.calls.append(("references",))

    def fail_report_analysis(self, report_id, country, region, generation_token, priority="standard"):
        self.calls.append(("fail", generation_token, priority))

    def restore_report_analysis(self, report_id, country, region, generation_token):
        self.calls.append(("restore", generation_token))
        return self.restored

    def record_report_agent_trace(self, report_id, country, region, generation_token, trace):
        self.calls.append(("trace", generation_token, trace))
        if self.trace_error:
            raise ReportRepositoryError(self.trace_error)
        return True

    def stored_trace(self):
        [(_, _, trace)] = self.named("trace")
        return trace

    def named(self, name):
        return [call for call in self.calls if call[0] == name]


def integrity(*, missing=False):
    """Real Integrity checks; only the report history is fixed. missing=True: no time or place given."""
    current = DuplicateReport(id=str(REPORT_ID), country="lk", region="western", redacted_text=SOURCE,
        received_at=datetime(2026, 12, 5, tzinfo=UTC),
        incident_date=None if missing else date(2026, 12, 4), grid_id=None if missing else "grid")
    context = DuplicateContext(current=current, current_information=ReportInformation(
        incident_time_provided=not missing, approximate_location_provided=not missing))
    return IntegrityAgent(history_loader=Mock(return_value=context))


async def run(db, classifier, severities, *, missing=False, record=None, integrity_factory=None, logger=None):
    assessor = MockSeverityAssessor([assessment(severity) for severity in severities])
    jobs = []

    def job_factory(repository, country):
        jobs.append(repository)
        return make_job(repository, classifier, assessor, MockIncidentAnalysisReviewer(),
                        MockIncidentAnalysisReviser(), CapturedLogger(), critic_enabled=False)

    record = record if record is not None else Mock(return_value=True)
    logger = logger if logger is not None else CapturedLogger()
    outcome = await run_report_graph(
        REPORT_ID, "lk", "western", repository=db, job_factory=job_factory,
        integrity_agent_factory=integrity_factory or (lambda: integrity(missing=missing)),
        record_check=record, logger=logger)
    return SimpleNamespace(outcome=outcome, record=record, log=logger.text, jobs=jobs)


def completed_line(log: str) -> dict:
    line = next(part for part in log.split("report_graph_completed ")[1:])
    return dict(item.split("=", 1) for item in line.split())


@pytest.mark.asyncio
async def test_an_accepted_report_is_saved_once_with_the_claimed_generation_and_marked_checked():
    db = FakeReportDb()
    result = await run(db, SequenceClassifier(analysis(severity="low", summary_en=SUMMARY)), ["low"])
    assert result.outcome == "saved"
    [complete] = db.named("complete")
    assert complete[1] == TOKEN and complete[2].severity == "low" and complete[3]["escalate"] is False
    assert db.named("fail") == [] and len(db.named("start")) == 1 and len(db.named("read")) == 1
    message, decision, token = result.record.call_args.args
    assert message.sender == "integrity" and message.case_id == str(REPORT_ID) and token == TOKEN
    assert message.content.passed and decision.action == "continue_processing"
    fields = completed_line(result.log)
    assert fields["decision"] == "accept" and fields["evidence_quality"] == "sufficient"
    assert fields["revisions"] == "0" and fields["integrity_recorded"] == "True"


@pytest.mark.asyncio
async def test_omitted_missing_information_gets_one_revision_and_only_the_revision_is_saved():
    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low"), analysis(severity="low", missing_details=["time", "location"]))
    result = await run(db, classifier, ["low", "low"], missing=True)
    assert classifier.calls[1]["integrity_feedback"] == "ANALYSIS_OMITTED_MISSING_INFORMATION"
    [complete] = db.named("complete")
    assert complete[2].missing_details == ["time", "location"]
    fields = completed_line(result.log)
    assert fields["revisions"] == "1" and fields["reanalysis_reason"] == "ANALYSIS_OMITTED_MISSING_INFORMATION"
    assert fields["decision"] == "ask_follow_up" and fields["evidence_quality"] == "insufficient"
    kinds = [part.split()[0] for part in result.log.split("kind=")[1:]]
    assert kinds == ["analyse", "check", "revise", "recheck"]


@pytest.mark.asyncio
async def test_a_second_disagreement_never_starts_a_third_analysis():
    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low"), analysis(severity="low"))
    result = await run(db, classifier, ["low", "low"], missing=True)
    assert len(classifier.calls) == 2 and len(result.jobs) == 2
    assert len(db.named("complete")) == 1
    assert completed_line(result.log)["revisions"] == "1"


@pytest.mark.asyncio
async def test_high_severity_is_escalated_at_high_priority():
    db = FakeReportDb()
    result = await run(db, SequenceClassifier(analysis(severity="high")), ["high"])
    [complete] = db.named("complete")
    assert complete[3]["escalate"] is True and complete[3]["priority"] == "high"
    assert completed_line(result.log)["decision"] == "escalate"


@pytest.mark.asyncio
async def test_an_urgent_report_is_not_held_back_for_a_revision():
    # A serious red flag escalates at high priority even at low severity. Integrity's
    # disagreement is recorded, but the report goes to the officer without another run.
    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low", red_flags=["in_danger_now"]), analysis(severity="low"))
    result = await run(db, classifier, ["low", "low"], missing=True)
    assert len(classifier.calls) == 1
    [complete] = db.named("complete")
    assert complete[3]["escalate"] is True and complete[3]["priority"] == "high"
    fields = completed_line(result.log)
    assert fields["urgent_revision_skipped"] == "True" and fields["revisions"] == "0"


@pytest.mark.asyncio
async def test_a_failed_analysis_opens_the_officer_case_and_is_not_marked_checked():
    db = FakeReportDb()
    result = await run(db, SequenceClassifier(None), [])
    assert result.outcome == "failed"
    assert db.named("fail") == [("fail", TOKEN, "standard")] and db.named("complete") == []
    result.record.assert_not_called()


@pytest.mark.asyncio
async def test_a_save_failure_falls_back_to_the_failed_analysis_case_and_is_not_marked_checked():
    db = FakeReportDb(complete_error="repository_unavailable")
    result = await run(db, SequenceClassifier(analysis(severity="high")), ["high"])
    assert result.outcome == "failed" and db.named("fail") == [("fail", TOKEN, "high")]
    result.record.assert_not_called()


@pytest.mark.asyncio
async def test_without_migration_018_the_report_is_still_saved_and_left_to_the_backup_worker():
    db = FakeReportDb()
    record = Mock(side_effect=RuntimeError("report_graph_integrity_save_unavailable"))
    result = await run(db, SequenceClassifier(analysis(severity="low")), ["low"], record=record)
    assert result.outcome == "saved" and len(db.named("complete")) == 1
    assert "report_graph_integrity_not_recorded" in result.log
    assert completed_line(result.log)["integrity_recorded"] == "False"


@pytest.mark.asyncio
async def test_a_broken_graph_runs_the_plain_job_on_the_same_claim():
    db = FakeReportDb()

    def broken():
        raise RuntimeError("fictional orchestration bug")

    result = await run(db, SequenceClassifier(analysis(severity="medium")), ["medium"], integrity_factory=broken)
    assert result.outcome == "fallback_job"
    [complete] = db.named("complete")
    assert complete[1] == TOKEN and len(db.named("start")) == 1


@pytest.mark.asyncio
async def test_a_tap_details_rerun_never_goes_below_the_saved_result():
    db = FakeReportDb(previous={"incident_type": "stalking", "severity": "high", "red_flags": []})
    result = await run(db, SequenceClassifier(analysis(severity="low")), ["low"])
    [complete] = db.named("complete")
    assert complete[2].severity == "high" and complete[2].incident_type == "stalking"
    assert result.outcome == "saved"


@pytest.mark.asyncio
async def test_a_failed_tap_details_rerun_restores_the_earlier_result():
    db = FakeReportDb(previous={"incident_type": "stalking", "severity": "medium", "red_flags": []})
    result = await run(db, SequenceClassifier(None), [])
    assert result.outcome == "restored"
    assert db.named("restore") == [("restore", TOKEN)] and db.named("fail") == [] and db.named("complete") == []


@pytest.mark.asyncio
async def test_a_withdrawn_or_already_finished_report_is_left_alone():
    withdrawn = FakeReportDb(read_error="report_withdrawn")
    assert (await run(withdrawn, SequenceClassifier(), [])).outcome == "withdrawn"
    finished = FakeReportDb(state="completed")
    assert (await run(finished, SequenceClassifier(), [])).outcome == "already_done"
    for db in (withdrawn, finished):
        assert db.named("complete") == db.named("fail") == []


@pytest.mark.asyncio
async def test_the_logs_never_carry_report_text_or_the_summary():
    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low", summary_en=SUMMARY),
                                    analysis(severity="low", summary_en=SUMMARY, missing_details=["time"]))
    result = await run(db, classifier, ["low", "low"], missing=True)
    for private in (ENGLISH, SOURCE, SUMMARY, "Fictional"):
        assert private not in result.log


@pytest.mark.asyncio
async def test_the_switch_chooses_the_graph_or_the_plain_job(monkeypatch):
    calls = []

    async def graph(*args):
        calls.append("graph")

    async def job(*args):
        calls.append("job")

    monkeypatch.setattr(report_pipeline, "run_report_graph", graph)
    monkeypatch.setattr(report_pipeline, "run_incident_analysis_job", job)
    for enabled in (True, False):
        monkeypatch.setattr(report_pipeline, "get_settings", lambda enabled=enabled: SimpleNamespace(report_graph_enabled=enabled))
        await report_pipeline.run_report_analysis(REPORT_ID, "lk", "western")
    assert calls == ["graph", "job"]



@pytest.mark.asyncio
async def test_the_trace_viewer_reads_the_pipeline_log_in_order():
    from scripts.show_trace import report_steps_from_log

    logger = CapturedLogger()
    classifier = SequenceClassifier(analysis(severity="low"), analysis(severity="low", missing_details=["time"]))
    await run(FakeReportDb(), classifier, ["low", "low"], missing=True, logger=logger)
    steps = "\n".join(report_steps_from_log(logger.messages, str(REPORT_ID)))
    order = [steps.index(text) for text in (
        "Incident Analysis analysed the report", "Integrity checked the analysis: DISAGREED",
        "Incident Analysis revised the analysis", "Integrity checked the analysis again",
        "Graph finished: 1 revision(s)")]
    assert order == sorted(order)


# --- The stored trace (claim c3, migration 023) ---------------------------------------------------

@pytest.mark.asyncio
async def test_a_saved_report_stores_its_handoffs_after_the_save_with_the_same_generation():
    db = FakeReportDb()
    result = await run(db, SequenceClassifier(analysis(severity="high")), ["high"])
    names = [call[0] for call in db.calls]
    assert names.index("complete") < names.index("trace")
    [(_, token, trace)] = db.named("trace")
    assert token == TOKEN
    assert [(step.agent, step.kind) for step in trace.steps] == [("incident_analysis", "analyse"), ("integrity", "check")]
    assert trace.steps[0].severity == "high" and trace.decision == "escalate"
    assert trace.escalate is True and trace.priority == "high" and trace.revisions == 0
    assert trace.integrity_recorded is True
    assert completed_line(result.log)["trace_recorded"] == "True"


@pytest.mark.asyncio
async def test_the_stored_trace_shows_the_revision_in_order():
    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low"), analysis(severity="low", missing_details=["time", "location"]))
    await run(db, classifier, ["low", "low"], missing=True)
    trace = db.stored_trace()
    assert [step.kind for step in trace.steps] == ["analyse", "check", "revise", "recheck"]
    assert trace.steps[1].request_reanalysis is True and trace.steps[2].missing == ["time", "location"]
    assert trace.revisions == 1 and trace.reanalysis_reason == "ANALYSIS_OMITTED_MISSING_INFORMATION"
    assert trace.decision == "ask_follow_up" and trace.evidence_quality == "insufficient"


@pytest.mark.asyncio
async def test_the_stored_trace_never_carries_report_text_or_the_summary():
    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low", summary_en=SUMMARY),
                                    analysis(severity="low", summary_en=SUMMARY, missing_details=["time"]))
    await run(db, classifier, ["low", "low"], missing=True)
    stored = db.stored_trace().model_dump_json()
    for private in (ENGLISH, SOURCE, SUMMARY, "Fictional", "bus stop"):
        assert private not in stored


@pytest.mark.asyncio
async def test_a_trace_that_cannot_be_stored_never_undoes_the_saved_report():
    # Before migration 023 the RPC does not exist: the report is saved and the log keeps the steps.
    db = FakeReportDb(trace_error="repository_unavailable")
    result = await run(db, SequenceClassifier(analysis(severity="low")), ["low"])
    assert result.outcome == "saved" and len(db.named("complete")) == 1 and db.named("fail") == []
    assert "report_graph_trace_not_recorded" in result.log and "report_graph_step" in result.log
    assert completed_line(result.log)["trace_recorded"] == "False"


@pytest.mark.asyncio
async def test_no_trace_is_stored_when_the_analysis_was_not_saved():
    db = FakeReportDb(complete_error="repository_unavailable")
    await run(db, SequenceClassifier(analysis(severity="low")), ["low"])
    assert db.named("trace") == []


def test_the_trace_schema_refuses_free_text_and_a_second_revision():
    from pydantic import ValidationError

    from app.shared.schemas.report_agent_trace import ReportAgentTrace

    good = {"steps": [{"step": 1, "agent": "integrity", "kind": "check", "passed": True,
                       "request_reanalysis": False, "latency_ms": 1}],
            "revisions": 0, "urgent_revision_skipped": False, "decision": "accept", "escalate": False,
            "integrity_recorded": True}
    ReportAgentTrace.model_validate(good)
    for bad in ({**good, "revisions": 2}, {**good, "reanalysis_reason": "he followed me"},
                {**good, "summary": "x"},
                {**good, "steps": [{**good["steps"][0], "reasons": ["near the bus stop"]}]}):
        with pytest.raises(ValidationError):
            ReportAgentTrace.model_validate(bad)


@pytest.mark.asyncio
async def test_the_trace_viewer_prints_the_stored_trace_in_order():
    from scripts.show_trace import report_steps_from_trace

    db = FakeReportDb()
    classifier = SequenceClassifier(analysis(severity="low"), analysis(severity="low", missing_details=["time"]))
    await run(db, classifier, ["low", "low"], missing=True)
    steps = "\n".join(report_steps_from_trace(db.stored_trace().model_dump(mode="json")))
    order = [steps.index(text) for text in (
        "Incident Analysis analysed the report", "Integrity checked the analysis: DISAGREED",
        "Incident Analysis revised the analysis", "missing details: time",
        "Integrity checked the analysis again", "Graph finished: 1 revision(s)")]
    assert order == sorted(order)
