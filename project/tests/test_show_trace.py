"""Owner C: the dev trace viewer reads traces in order and never asks for report text (no network)."""

import json
from pathlib import Path

from scripts.show_trace import describe_journey, report_from_db, report_steps_from_log

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "route-walk" / "agent-trace.json"


def test_a_rejected_draft_is_shown_with_its_reason_and_the_approved_revision() -> None:
    messages = json.loads(SAMPLE.read_text(encoding="utf-8"))["messages"]
    text = "\n".join(describe_journey(messages, source="route_risk_agent"))
    order = [text.index(step) for step in (
        "Integrity checked the reported areas", "Route Risk drafted advice", "Integrity REJECTED draft 1",
        "Route Risk revised the advice (draft 2)", "Integrity APPROVED draft 2")]
    assert order == sorted(order)
    assert "Why: unfaithful_claim" in text
    assert "2 draft(s), 1 revision(s) (the limit is 1)" in text
    # Dispatches from the orchestrator are folded into the replies, not printed as steps.
    assert "STUB: dispatch" not in text


def test_report_stages_come_from_the_log_for_that_report_only() -> None:
    report = "11111111-1111-4111-8111-111111111111"
    other = "22222222-2222-4222-8222-222222222222"
    log = [json.dumps({"message": message}) for message in (
        f"incident_analysis_severity_stage report_id={report} stage=assessor reason_code=initial_assessment "
        "sample=0 severity=medium confidence=0.55 factor_values={}",
        f"incident_analysis_severity_stage report_id={other} stage=assessor reason_code=initial_assessment",
        f"incident_analysis_severity_stage report_id={report} stage=critic reason_code=challenge_ungrounded "
        "factor_values={}",
        f"incident_analysis_job_completed report_id={report} code=completed latency_ms=4200.000",
    )] + ["not json at all"]
    steps = report_steps_from_log(log, report)
    assert steps == [
        "   - Severity assessor: first assessment (severity medium, confidence 0.55)",
        "   - Severity critic: challenge not backed by the text, so ignored",
        "   - Analysis finished (4.2 s)",
    ]


class _Query:
    def __init__(self, db, table):
        self.db, self.table = db, table

    def select(self, columns):
        self.db.selected.append((self.table, columns))
        return self

    def eq(self, *_):
        return self

    def order(self, *_, **__):
        return self

    def limit(self, *_):
        return self

    def execute(self):
        rows = {
            "reports": [{"id": "r1", "reference_code": "SS-TEST0001", "country": "lk", "region": "western",
                         "status": "received", "received_at": "2026-12-05T08:00:00Z", "input_method": "text"}],
            "report_integrity_checks": [{"state": "completed", "flags": [], "result": {"status": "completed"}}],
            "report_analyses": [{"state": "failed", "model_id": "m", "severity_review_trace": []}],
            "report_cases": [{"id": "c1", "priority": "high", "reason": "analysis_failed", "state": "open"}],
            "authority_actions": [],
        }[self.table]
        return type("Result", (), {"data": rows})()


class _FakeDb:
    def __init__(self):
        self.selected = []

    def table(self, name):
        return _Query(self, name)


def test_a_report_trace_never_reads_report_text_or_identity() -> None:
    db = _FakeDb()
    text = "\n".join(report_from_db(db, "SS-TEST0001", None))
    assert "priority high, reason analysis_failed" in text
    asked = " ".join(columns for _, columns in db.selected)
    for private in ("redacted_source_text", "english_text", "summary_en", "latitude", "longitude", "*"):
        assert private not in asked
    # The officer's written reason and identity stay in the console's action log.
    officer_columns = [columns.split(",") for table, columns in db.selected if table == "authority_actions"]
    assert all("reason" not in cols and "officer_email" not in cols and "officer_id" not in cols
               for cols in officer_columns)
