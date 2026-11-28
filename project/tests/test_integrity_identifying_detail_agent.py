"""Identifier preflight affects Integrity only; no report rewrite or reanalysis."""

from unittest.mock import Mock

from app.agents.integrity import agent as integrity_module
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.orchestrator.trace import apply_message, run_agent
from app.shared.schemas.case_record import CaseRecord, ReportRecord, RouteToolOutput


def case(text):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def context(text):
    return DuplicateContext(current=DuplicateReport(id="current", country="lk", region="western", redacted_text=text))


def test_identifier_signal_is_local_and_does_not_fetch_history_or_rewrite_report():
    text = "Contact person@example.invalid or 0770000000."
    original = case(text)
    before = original.model_dump_json()
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    result = agent.check_identifying_details(original)
    assert result.possible_identifying_details
    message = run_agent(agent, original, "integrity")
    assert message.content.reason == "POSSIBLE_IDENTIFYING_DETAILS"
    assert not message.content.passed and not message.content.request_reanalysis
    updated = apply_message(original, message)
    assert updated.decision == original.decision
    assert original.model_dump_json() == before
    assert updated.report.redacted_text == text
    assert "person@example.invalid" not in message.model_dump_json()
    assert "0770000000" not in message.model_dump_json()
    assert all(text not in entry.content for entry in updated.trace)
    loader.assert_not_called()


def test_direct_duplicate_and_spam_methods_respect_the_identifier_preflight():
    original = case("Contact person@example.invalid")
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    assert agent.check_duplicates(original).status == "not_checked"
    assert agent.check_spam(original).status == "not_checked"
    loader.assert_not_called()


def test_detector_failure_stops_only_integrity_work_without_exposing_diagnostics(monkeypatch):
    private = "fictional-private-provider-diagnostic"
    def fail(text):
        raise RuntimeError(private)
    monkeypatch.setattr(integrity_module, "inspect_identifying_details", fail)
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    original = case("A fictional report.")
    assert agent.check_identifying_details(original).status == "unavailable"
    assert agent.run(original).content.reason == "IDENTIFYING_DETAIL_CHECK_UNAVAILABLE"
    assert agent.check_duplicates(original).status == "unavailable"
    assert agent.check_spam(original).status == "unavailable"
    assert private not in agent.run(original).model_dump_json()
    loader.assert_not_called()


def test_invalid_detector_return_fails_closed(monkeypatch):
    monkeypatch.setattr(integrity_module, "inspect_identifying_details", lambda text: None)
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    assert agent.run(case("A fictional report.")).content.reason == "IDENTIFYING_DETAIL_CHECK_UNAVAILABLE"
    loader.assert_not_called()


def test_clear_supported_patterns_allow_existing_checks_without_overall_approval():
    text = "A fictional incident at [PERSON_1]'s bus stop."
    loader = Mock(return_value=context(text))
    agent = IntegrityAgent(history_loader=loader)
    message = agent.run(case(text))
    assert message.content.reason == "NO_DUPLICATE_IN_CANDIDATES"
    assert not message.content.passed
    loader.assert_called_once()


def test_blank_text_does_not_trigger_history_lookup():
    loader = Mock()
    assert IntegrityAgent(history_loader=loader).run(case(" \n ")).content.reason == "IDENTIFYING_DETAIL_TEXT_UNAVAILABLE"
    loader.assert_not_called()


def test_scope_mismatch_does_not_scan_or_fetch_history(monkeypatch):
    detector = Mock()
    monkeypatch.setattr(integrity_module, "inspect_identifying_details", detector)
    original = case("A fictional report.")
    original.region = "southern"
    loader = Mock()
    assert IntegrityAgent(history_loader=loader).check_identifying_details(original).status == "unavailable"
    detector.assert_not_called()
    loader.assert_not_called()


def test_no_report_or_route_workflow_keeps_existing_behavior():
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    empty = CaseRecord(id="case-empty", country="lk", region="western")
    assert agent.check_identifying_details(empty).status == "not_checked"
    assert agent.run(empty).content.reason == "STUB: no integrity audit performed; approval withheld."
    route = case("Contact person@example.invalid")
    route.route_tools = [RouteToolOutput(country="lk", region="western", route_id="route-1",
        time_minutes=10, distance_km=1, exposure_count=3)]
    assert agent.run(route).content.reason == "STUB: no integrity audit performed; approval withheld."
    loader.assert_not_called()


def test_identifier_results_do_not_leak_between_agent_runs():
    text = "A fictional report."
    loader = Mock(return_value=context(text))
    agent = IntegrityAgent(history_loader=loader)
    assert agent.run(case("Contact person@example.invalid")).content.reason == "POSSIBLE_IDENTIFYING_DETAILS"
    assert agent.run(case(text)).content.reason == "NO_DUPLICATE_IN_CANDIDATES"
    loader.assert_called_once()
