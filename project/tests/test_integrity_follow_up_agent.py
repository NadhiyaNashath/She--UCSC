"""Local suggestions reuse the missing-information check and preserve all decisions."""

from unittest.mock import Mock

import pytest

from app.agents.integrity import agent as integrity_module
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.missing_information import ReportInformation
from app.shared.schemas.case_record import CaseRecord, ReportRecord

TEXT = "Someone followed me yesterday evening near the fictional station."


def case(text=TEXT):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def context():
    return DuplicateContext(current=DuplicateReport(
        id="current", country="lk", region="western", redacted_text=TEXT),
        current_information=ReportInformation(
            incident_time_provided=False, approximate_location_provided=False))


def test_agent_prepares_suggestions_with_one_snapshot_and_no_case_changes():
    original = case()
    before = original.model_dump_json()
    loader = Mock(return_value=context())
    agent = IntegrityAgent(history_loader=loader)
    result = agent.suggest_follow_up_questions(original)
    assert [item.field for item in result.suggestions] == ["incident_time", "approximate_location"]
    assert result.requires_report_review
    assert original.model_dump_json() == before
    loader.assert_called_once()
    assert TEXT not in result.model_dump_json()
    # Existing message behavior and decision ownership remain unchanged.
    message = agent.run(original)
    assert message.content.reason == "MISSING_STRUCTURED_INFORMATION"
    assert not message.content.passed and not message.content.request_reanalysis
    assert original.model_dump_json() == before


@pytest.mark.parametrize("text,status", [("Contact 0770000000", "not_checked"), ("", "partial")])
def test_privacy_preflight_and_blank_description_do_not_fetch_history(text, status):
    loader = Mock()
    result = IntegrityAgent(history_loader=loader).suggest_follow_up_questions(case(text))
    assert result.status == status
    if not text:
        assert [item.field for item in result.suggestions] == ["incident_description"]
    else:
        assert not result.suggestions
    loader.assert_not_called()


def test_absent_report_or_mismatched_scope_does_not_fetch_history():
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    empty = CaseRecord(id="case-1", country="lk", region="western")
    assert agent.suggest_follow_up_questions(empty).status == "not_checked"
    wrong_scope = case()
    wrong_scope.region = "other"
    assert agent.suggest_follow_up_questions(wrong_scope).status == "unavailable"
    loader.assert_not_called()


def test_disabled_history_does_not_create_time_or_location_questions():
    result = IntegrityAgent(history_loader=None).suggest_follow_up_questions(case())
    assert result.status == "partial" and not result.suggestions
    assert result.unassessed_fields == ("incident_time", "approximate_location")


def test_history_failure_and_unexpected_tool_failure_are_sanitized(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("private-report-and-credentials")
    result = IntegrityAgent(history_loader=fail).suggest_follow_up_questions(case())
    assert result.status == "unavailable" and not result.suggestions
    monkeypatch.setattr(integrity_module, "prepare_follow_up_questions", fail)
    result = IntegrityAgent(history_loader=None).suggest_follow_up_questions(case())
    assert result.status == "unavailable" and not result.suggestions
    assert "private" not in result.model_dump_json()


def test_suggestions_are_not_retained_between_calls():
    loader = Mock(side_effect=[context(), None])
    agent = IntegrityAgent(history_loader=loader)
    assert len(agent.suggest_follow_up_questions(case()).suggestions) == 2
    assert not agent.suggest_follow_up_questions(case()).suggestions
    assert loader.call_count == 2
