"""Offline report-node boundaries and real LangGraph interoperability."""

from datetime import UTC, date, datetime
from unittest.mock import Mock

import pytest
from langgraph.graph import END, START, StateGraph

from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.decisions import IntegrityDecision
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.missing_information import ReportInformation
from app.agents.integrity.node import ReportIntegrityState, assess_report_message, build_report_integrity_node, report_snapshot
from app.agents.orchestrator.trace import apply_message
from app.shared.schemas.agent_message import IncidentAnalysisOutput
from app.shared.schemas.case_record import CaseRecord, ReportRecord

TEXT = "Someone followed me near the station yesterday evening."


def case(severity="low", summary="A following incident was reported.", follow_up=False):
    return CaseRecord(id="case-1", country="lk", region="western",
        report=ReportRecord(id="report-1", country="lk", region="western", redacted_text=TEXT),
        incident_analysis=IncidentAnalysisOutput(severity=severity, summary=summary, needs_follow_up=follow_up))


def agent(*, missing=False):
    current = DuplicateReport(id="report-1", country="lk", region="western", redacted_text=TEXT,
        received_at=datetime(2026, 12, 5, tzinfo=UTC),
        incident_date=None if missing else date(2026, 12, 4), grid_id=None if missing else "grid")
    context = DuplicateContext(current=current, current_information=ReportInformation(
        incident_time_provided=not missing, approximate_location_provided=not missing))
    return IntegrityAgent(history_loader=Mock(return_value=context))


def test_clean_analysis_passes_checks_without_mutating_input_or_echoing_text():
    original = case()
    before = original.model_dump_json()
    assessor = agent()
    message = assess_report_message(original, agent=assessor)
    assert message.sender == "integrity" and message.case_id == original.id
    assert message.content.passed and message.content.evidence_quality == "sufficient"
    assert not message.content.request_reanalysis
    assessor.history_loader.assert_called_once()
    assert original.model_dump_json() == before and TEXT not in message.model_dump_json()


@pytest.mark.parametrize("severity,follow_up", [("high", True), ("low", False)])
def test_missing_information_disagrees_with_analysis(severity, follow_up):
    message = assess_report_message(case(severity=severity, follow_up=follow_up), agent=agent(missing=True))
    assert not message.content.passed
    assert message.content.evidence_quality == "insufficient"
    assert message.content.request_reanalysis
    assert any("MISSING_INFORMATION" in reason for reason in message.content.reasons)


def test_missing_information_already_acknowledged_is_not_a_low_severity_disagreement():
    message = assess_report_message(case(follow_up=True), agent=agent(missing=True))
    assert not message.content.passed and not message.content.request_reanalysis


@pytest.mark.parametrize("summary", ["", "   ", "STUB: incident analysis pending."])
def test_empty_or_placeholder_required_summary_requests_reanalysis(summary):
    message = assess_report_message(case(summary=summary), agent=agent())
    assert not message.content.passed and message.content.request_reanalysis
    assert "ANALYSIS_REQUIRED_FIELDS_EMPTY" in message.content.reasons


def test_missing_analysis_requests_reanalysis():
    original = case()
    original.incident_analysis = None
    assert assess_report_message(original, agent=agent()).content.request_reanalysis


def test_unresolved_findings_still_signal_disagreement_so_graph_owns_retry_limit():
    assessor = agent(missing=True)
    message = assess_report_message(case(severity="high"), agent=assessor, completed_retries=1)
    assert not message.content.passed and message.content.request_reanalysis


def test_unavailable_history_is_not_reported_as_confirmed_missing_information():
    message = assess_report_message(case(severity="high"), agent=IntegrityAgent(history_loader=None))
    assert not message.content.passed and not message.content.request_reanalysis
    assert message.content.evidence_quality == "limited"


@pytest.mark.parametrize("count", [-1, True, "1"])
def test_invalid_retry_counter_never_runs_tools(count):
    assessor = Mock(spec=IntegrityAgent)
    with pytest.raises(ValueError):
        assess_report_message(case(), completed_retries=count, agent=assessor)
    assessor.assess_report.assert_not_called()


def test_tool_exception_and_case_mutation_fail_closed_without_diagnostics():
    original = case()
    before = original.model_dump_json()
    assessor = Mock(spec=IntegrityAgent)
    assessor.assess_report.side_effect = RuntimeError("private credential sentinel")
    message = assess_report_message(original, agent=assessor)
    assert not message.content.passed and message.content.evidence_quality == "insufficient"
    assert "sentinel" not in message.model_dump_json()

    def mutate(snapshot, **kwargs):
        snapshot.region = "other"
        return IntegrityDecision(action="continue_processing", reasons=("NO_BLOCKING_TOOL_FINDING",))

    assessor.assess_report.side_effect = mutate
    assert not assess_report_message(original, agent=assessor).content.passed
    assert original.model_dump_json() == before


def test_node_can_be_added_to_a_real_report_graph_and_message_applied():
    graph = StateGraph(ReportIntegrityState)
    graph.add_node("integrity", build_report_integrity_node(agent()))
    graph.add_edge(START, "integrity")
    graph.add_edge("integrity", END)
    original = case()
    result = graph.compile().invoke({"case": original, "messages": [], "completed_retries": 0})
    assert len(result["messages"]) == 1
    checked = apply_message(original, result["messages"][0])
    assert checked.integrity.passed and checked.incident_analysis == original.incident_analysis
    assert len(checked.trace) == 2
    assert result["report_integrity_decision"].publication_allowed is False


def test_parallel_checks_do_not_mistake_pending_analysis_for_an_empty_analysis():
    original = case()
    original.incident_analysis = None
    result = build_report_integrity_node(agent(), compare_analysis=False)({"case": original})
    assert not result["messages"][0].content.request_reanalysis


def test_assessment_and_reaudit_reuse_original_checks_without_loading_history_again():
    original = case()
    assessor = agent()
    checks = build_report_integrity_node(assessor, compare_analysis=False)({"case": original})
    original.incident_analysis.summary = ""
    compare = build_report_integrity_node(assessor)
    first = compare({"case": original, **checks})
    assert first["messages"][0].content.request_reanalysis
    original.incident_analysis.summary = "An incident was reported."
    second = compare({"case": original, **first, "completed_retries": 1})
    assert second["messages"][0].content.passed
    assessor.history_loader.assert_called_once()


def test_cache_for_another_report_is_rejected_without_tools():
    original = case()
    assessor = agent()
    checks = build_report_integrity_node(assessor)({"case": original})
    original.report.redacted_text = "A different incident."
    assert report_snapshot(original) != checks["report_integrity_snapshot"]
    with pytest.raises(ValueError, match="integrity_findings_report_mismatch"):
        build_report_integrity_node(assessor)({"case": original, **checks})
    assessor.history_loader.assert_called_once()
