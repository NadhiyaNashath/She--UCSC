"""Integrity-only integration; existing agent/decision contracts stay unchanged."""

from unittest.mock import Mock

from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.orchestrator.trace import apply_message, run_agent
from app.shared.schemas.case_record import CaseRecord, ReportRecord, RouteToolOutput

TEXT = "A fictional incident near a fictional bus stop."


def case():
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=TEXT))


def context(previous_text=TEXT):
    return DuplicateContext(
        current=DuplicateReport(id="current", country="lk", region="western", redacted_text=TEXT),
        previous_reports=(DuplicateReport(id="previous", country="lk", region="western",
                                         redacted_text=previous_text),))


def test_duplicate_flag_preserves_report_decision_and_does_not_request_incident_reanalysis():
    original = case()
    before = original.model_dump_json()
    agent = IntegrityAgent(history_loader=lambda report: context())
    result = agent.check_duplicates(original)
    assert result.possible_duplicate and result.matches[0].report_id == "previous"
    message = run_agent(agent, original, "integrity")
    assert message.content.reason == "POSSIBLE_DUPLICATE"
    assert message.content.passed is False  # Remaining integrity checks are not implemented.
    assert message.content.request_reanalysis is False
    updated = apply_message(original, message)
    assert updated.decision == original.decision
    assert original.model_dump_json() == before
    assert TEXT not in message.model_dump_json()
    assert all(TEXT not in entry.content for entry in updated.trace)


def test_no_match_is_not_an_overall_integrity_approval():
    agent = IntegrityAgent(history_loader=lambda report: context("Different fictional report"))
    result = agent.check_duplicates(case())
    assert result.status == "checked" and not result.possible_duplicate
    message = agent.run(case())
    assert message.content.reason == "NO_DUPLICATE_IN_CANDIDATES"
    assert not message.content.passed


def test_repeated_runs_do_not_reuse_previous_report_content_or_findings():
    loader = Mock(side_effect=[context(), context("Different report")])
    agent = IntegrityAgent(history_loader=loader)
    assert agent.run(case()).content.reason == "POSSIBLE_DUPLICATE"
    assert agent.run(case()).content.reason == "NO_DUPLICATE_IN_CANDIDATES"
    assert loader.call_count == 2


def test_missing_history_is_not_reported_as_no_duplicates():
    assert IntegrityAgent(history_loader=None).run(case()).content.reason == "DUPLICATE_CHECK_NOT_RUN"
    assert IntegrityAgent(history_loader=lambda report: None).run(case()).content.reason == "DUPLICATE_CHECK_NOT_RUN"


def test_provider_failure_has_no_sensitive_diagnostic_in_output_or_trace():
    def fail(report):
        raise RuntimeError("fictional-private-provider-body-and-credential")
    agent = IntegrityAgent(history_loader=fail)
    message = agent.run(case())
    assert message.content.reason == "DUPLICATE_CHECK_UNAVAILABLE"
    assert "fictional-private" not in message.model_dump_json()


def test_loader_receives_an_isolated_report_copy():
    original = case()
    def loader(report):
        report.redacted_text = "Mutated provider copy"
        return context()
    assert IntegrityAgent(history_loader=loader).check_duplicates(original).possible_duplicate
    assert original.report.redacted_text == TEXT


def test_mismatched_history_current_report_is_not_used():
    for changes in ({"id": "other"}, {"country": "us"}, {"region": "southern"},
                    {"redacted_text": "Different report"}):
        data = context()
        forged = data.model_copy(update={"current": data.current.model_copy(update=changes)})
        agent = IntegrityAgent(history_loader=lambda report: forged)
        assert agent.run(case()).content.reason == "DUPLICATE_CHECK_UNAVAILABLE"


def test_geographic_scope_mismatch_does_not_call_history():
    original = case()
    original.region = "southern"
    loader = Mock()
    assert IntegrityAgent(history_loader=loader).check_duplicates(original).status == "unavailable"
    loader.assert_not_called()


def test_routes_and_empty_cases_keep_the_original_stub_behavior():
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    empty = CaseRecord(id="case-empty", country="lk", region="western")
    assert agent.run(empty).content.reason == "STUB: no integrity audit performed; approval withheld."
    route = case()
    route.route_tools = [RouteToolOutput(country="lk", region="western", route_id="r-1",
                                       time_minutes=10, distance_km=1, exposure_count=3)]
    assert agent.run(route).content.reason == "STUB: no integrity audit performed; approval withheld."
    loader.assert_not_called()
