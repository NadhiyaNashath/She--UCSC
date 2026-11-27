"""One scoped snapshot per assessment, no workflow writes or cross-agent changes."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock

import pytest

from app.agents.integrity import agent as integrity_module
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.decisions import DecisionPolicy
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.missing_information import ReportInformation
from app.agents.integrity.spam import SpamPolicy
from app.shared.schemas.case_record import CaseRecord, ReportRecord, RouteToolOutput

TEXT = "Someone followed me yesterday evening near the fictional station."
NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)


def case(text=TEXT):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def context(text=TEXT, count=0, information=None):
    current = DuplicateReport(id="current", country="lk", region="western", redacted_text=text,
        incident_date=date(2026, 11, 27), grid_id="fictional-grid", received_at=NOW)
    return DuplicateContext(current=current, current_information=information,
        previous_reports=tuple(current.model_copy(update={"id": f"previous-{index}",
            "received_at": NOW - timedelta(seconds=index + 1)}) for index in range(count)))


def test_assessment_runs_tools_once_and_changes_neither_case_nor_shared_output():
    original = case()
    before = original.model_dump_json()
    loader = Mock(return_value=context())
    agent = IntegrityAgent(history_loader=loader)
    result = agent.assess_report(original)
    assert result.action == "continue_processing"
    loader.assert_called_once()
    assert original.model_dump_json() == before
    assert TEXT not in result.model_dump_json()
    message = agent.run(original)
    assert message.content.reason == "NO_DUPLICATE_IN_CANDIDATES"
    assert not message.content.passed and not message.content.request_reanalysis
    assert original.model_dump_json() == before


def test_fifth_matching_submission_continues_with_both_flags_and_no_rejection():
    agent = IntegrityAgent(history_loader=lambda report: context(count=4))
    result = agent.assess_report(case())
    assert result.action == "continue_processing"
    assert result.flags == ("possible_duplicate", "similar_report_burst")
    assert not result.questions and not result.publication_allowed


def test_follow_up_is_conditional_even_when_narrative_may_already_answer_it():
    current = DuplicateReport(id="current", country="lk", region="western", redacted_text=TEXT,
        received_at=NOW)
    snapshot = DuplicateContext(current=current, current_information=ReportInformation(
        incident_time_provided=False, approximate_location_provided=False))
    original = case()
    agent = IntegrityAgent(history_loader=lambda report: snapshot,
        decision_policy=DecisionPolicy(max_follow_up_questions=1))
    result = agent.assess_report(original)
    assert result.action == "request_clarification" and len(result.questions) == 1
    assert result.text_assessment_required
    assert result.missing_fields == ("incident_time", "approximate_location")
    assert TEXT not in result.model_dump_json()


def test_privacy_findings_stop_history_and_recommend_redaction_without_rewriting():
    original = case("Contact person@example.invalid about the incident.")
    before = original.model_dump_json()
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    result = agent.assess_report(original)
    assert result.action == "redact_and_recheck"
    assert result.flags == ("possible_identifying_details",)
    assert "person@example.invalid" not in result.model_dump_json()
    assert original.model_dump_json() == before
    assert agent.assess_report(original, completed_retries=2).action == "processing_error"
    loader.assert_not_called()


def test_empty_report_requests_description_without_history_lookup():
    loader = Mock()
    result = IntegrityAgent(history_loader=loader).assess_report(case(""))
    assert result.action == "request_clarification"
    assert [item.field for item in result.questions] == ["incident_description"]
    loader.assert_not_called()


def test_failed_lookup_recommends_bounded_retries_without_retrying_inside_assessment():
    loader = Mock(side_effect=RuntimeError("private-credentials"))
    agent = IntegrityAgent(history_loader=loader)
    result = agent.assess_report(case())
    assert result.action == "retry" and result.retries_remaining == 2
    loader.assert_called_once()
    assert "private" not in result.model_dump_json()
    assert agent.assess_report(case(), completed_retries=2).action == "processing_error"


def test_unavailable_source_and_unknown_fields_do_not_produce_questions():
    result = IntegrityAgent(history_loader=None).assess_report(case())
    assert result.action == "retry" and not result.questions
    assert result.unassessed_fields == ("incident_time", "approximate_location")


def test_configured_spam_thresholds_are_respected_without_rejection():
    text = "A fictional incident. https://example.invalid/a https://example.invalid/b https://example.invalid/c"
    agent = IntegrityAgent(history_loader=lambda report: context(text), spam_policy=SpamPolicy(link_minimum=3))
    result = agent.assess_report(case(text))
    assert result.action == "continue_processing" and "excessive_links" in result.flags
    assert "SPAM_USEFULNESS_NOT_ASSESSED" in result.limitations


def test_missing_report_routes_and_scope_mismatch_do_not_call_history():
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    assert agent.assess_report(CaseRecord(id="case-1", country="lk", region="western")).action == "not_assessed"
    original = case()
    original.route_tools = [RouteToolOutput(country="lk", region="western", route_id="route-1",
        time_minutes=10, distance_km=1, exposure_count=3)]
    assert agent.assess_report(original).reasons == ("ROUTE_ASSESSMENT_NOT_SUPPORTED",)
    wrong_scope = case()
    wrong_scope.region = "other"
    assert agent.assess_report(wrong_scope).reasons == ("REPORT_SCOPE_MISMATCH",)
    loader.assert_not_called()


@pytest.mark.parametrize("count", [-1, True, "1"])
def test_invalid_retry_count_is_rejected_before_lookup(count):
    loader = Mock()
    result = IntegrityAgent(history_loader=loader).assess_report(case(), completed_retries=count)
    assert result.action == "processing_error" and result.reasons == ("INVALID_ASSESSMENT_INPUT",)
    loader.assert_not_called()


def test_stale_or_failing_tool_results_never_become_clean_assessments(monkeypatch):
    stale = context("Different narrative.")
    result = IntegrityAgent(history_loader=lambda report: stale).assess_report(case())
    assert result.action == "retry"
    def fail(*args, **kwargs):
        raise RuntimeError("private-report")
    monkeypatch.setattr(integrity_module, "decide_integrity", fail)
    result = IntegrityAgent(history_loader=lambda report: context()).assess_report(case())
    assert result.action == "processing_error" and "private-report" not in result.model_dump_json()


def test_flags_and_retry_state_are_not_cached_between_reports():
    loader = Mock(side_effect=[context(count=4), context()])
    agent = IntegrityAgent(history_loader=loader)
    assert "similar_report_burst" in agent.assess_report(case()).flags
    result = agent.assess_report(case(), completed_retries=1)
    assert result.action == "continue_processing" and not result.flags
    assert result.retries_remaining == 1 and loader.call_count == 2
