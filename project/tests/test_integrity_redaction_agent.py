"""Redaction operates only on a copy; no history, writes, decisions or follow-ups."""

from unittest.mock import Mock

from app.agents.integrity import agent as integrity_module
from app.agents.integrity.agent import IntegrityAgent
from app.shared.schemas.case_record import CaseRecord, ReportRecord, RouteToolOutput


def case(text="Contact person@example.invalid about the incident."):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def test_agent_returns_cleaned_copy_without_mutating_case_or_loading_history():
    original = case()
    before = original.model_dump_json()
    loader = Mock()
    result = IntegrityAgent(history_loader=loader).redact_and_recheck(original)
    assert result.cleaned_text == "Contact [EMAIL_1] about the incident."
    assert result.supported_patterns_clear
    assert original.model_dump_json() == before
    loader.assert_not_called()


def test_assessment_and_shared_run_still_recommend_redaction_without_copy_in_messages():
    original = case()
    agent = IntegrityAgent(history_loader=Mock())
    assert agent.redact_and_recheck(original).changed
    decision = agent.assess_report(original)
    message = agent.run(original)
    assert decision.action == "redact_and_recheck"
    assert message.content.reason == "POSSIBLE_IDENTIFYING_DETAILS"
    assert not message.content.passed
    for result in (decision, message):
        assert "person@example.invalid" not in result.model_dump_json()
        assert "Contact [EMAIL_1]" not in result.model_dump_json()
    assert original.report.redacted_text == "Contact person@example.invalid about the incident."


def test_no_report_routes_or_wrong_scope_never_call_redactor(monkeypatch):
    redactor = Mock()
    monkeypatch.setattr(integrity_module, "clean_and_recheck", redactor)
    agent = IntegrityAgent(history_loader=Mock())
    empty = CaseRecord(id="case-1", country="lk", region="western")
    assert agent.redact_and_recheck(empty).status == "not_checked"
    wrong_scope = case()
    wrong_scope.region = "other"
    assert agent.redact_and_recheck(wrong_scope).status == "unavailable"
    route = case()
    route.route_tools = [RouteToolOutput(country="lk", region="western", route_id="route-1",
        time_minutes=10, distance_km=1, exposure_count=3)]
    assert agent.redact_and_recheck(route).status == "not_checked"
    redactor.assert_not_called()


def test_agent_tool_failure_is_sanitized(monkeypatch, caplog):
    monkeypatch.setattr(integrity_module, "clean_and_recheck", Mock(side_effect=RuntimeError("private-diagnostic")))
    result = IntegrityAgent(history_loader=Mock()).redact_and_recheck(case())
    assert result.status == "unavailable" and result.cleaned_text is None
    assert "private-diagnostic" not in result.model_dump_json() and not caplog.text


def test_each_call_has_independent_placeholders_and_no_saved_text():
    agent = IntegrityAgent(history_loader=None)
    assert agent.redact_and_recheck(case()).cleaned_text == "Contact [EMAIL_1] about the incident."
    result = agent.redact_and_recheck(case("Call 0770000000."))
    assert result.cleaned_text == "Call [PHONE_1]."
    assert "EMAIL" not in result.cleaned_text
