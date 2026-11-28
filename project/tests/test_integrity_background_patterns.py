"""Saved-report checks reuse one snapshot and leave follow-ups/decisions alone."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import Mock

import pytest

from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.shared.schemas.case_record import CaseRecord, ReportRecord

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
TEXT = "Someone followed me near a fictional station."


def case(text=TEXT):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def context(count=0):
    current = DuplicateReport(id="current", country="lk", region="western", redacted_text=TEXT,
        received_at=NOW, incident_date=date(2026, 11, 27), grid_id="fictional-grid")
    return DuplicateContext(current=current, previous_reports=tuple(current.model_copy(update={
        "id": f"previous-{i}", "received_at": NOW - timedelta(seconds=i + 1)}) for i in range(count)))


def test_fifth_matching_submission_retains_duplicate_and_burst_metadata_only():
    original = case()
    before = original.model_dump_json()
    loader = Mock(return_value=context(4))
    agent = IntegrityAgent(history_loader=loader)
    agent.check_missing_information = Mock(side_effect=AssertionError("follow-ups must not run"))
    result = agent.check_report_patterns(original)
    assert result.status == "completed"
    assert result.flags == ("possible_duplicate", "possible_spam", "similar_report_burst")
    assert len(result.duplicates.matches) == 4 and result.spam.burst_report_count == 5
    assert TEXT not in result.model_dump_json()
    assert original.model_dump_json() == before
    loader.assert_called_once()
    agent.check_missing_information.assert_not_called()


@pytest.mark.parametrize("count,flags", [(0, ()), (1, ("possible_duplicate",)),
    (3, ("possible_duplicate",)), (4, ("possible_duplicate", "possible_spam", "similar_report_burst"))])
def test_burst_threshold_boundary(count, flags):
    result = IntegrityAgent(history_loader=lambda report: context(count)).check_report_patterns(case())
    assert result.flags == flags


@pytest.mark.parametrize("text,reason", [("Contact person@example.invalid", "SUPPORTED_IDENTIFIERS_REMAIN"),
                                        ("", "TEXT_UNAVAILABLE")])
def test_privacy_or_blank_text_blocks_without_history(text, reason):
    loader = Mock()
    result = IntegrityAgent(history_loader=loader).check_report_patterns(case(text))
    assert result.status == "blocked" and result.reason == reason
    assert result.duplicates.status == "not_checked" and result.spam.status == "not_checked"
    assert "person@example.invalid" not in result.model_dump_json()
    loader.assert_not_called()


def test_missing_or_failing_history_never_returns_completed():
    assert IntegrityAgent(history_loader=None).check_report_patterns(case()).status == "unavailable"
    result = IntegrityAgent(history_loader=Mock(side_effect=RuntimeError("private"))).check_report_patterns(case())
    assert result.status == "unavailable" and "private" not in result.model_dump_json()


def test_incomplete_burst_history_is_explicitly_partial():
    snapshot = context().model_copy(update={"candidates_truncated": True})
    result = IntegrityAgent(history_loader=lambda report: snapshot).check_report_patterns(case())
    assert result.status == "partial" and result.duplicates.candidates_truncated


def test_wrong_scope_does_not_load_history():
    original = case()
    original.region = "other"
    loader = Mock()
    assert IntegrityAgent(history_loader=loader).check_report_patterns(original).status == "unavailable"
    loader.assert_not_called()


@pytest.mark.parametrize("text,signal", [
    ("aaaaaaaaaaaaaa bbbbbbbbbbbb cccccccc aaaaaaa", "repeated_characters"),
    ("cat cat cat cat dog dog dog dog", "repeated_words"),
])
def test_grouped_repetition_is_included_in_saved_report_findings(text, signal):
    snapshot = context()
    snapshot = snapshot.model_copy(update={"current": snapshot.current.model_copy(update={"redacted_text": text})})
    result = IntegrityAgent(history_loader=lambda report: snapshot).check_report_patterns(case(text))
    assert result.status == "completed"
    assert result.flags == ("possible_spam", signal)
    assert text not in result.model_dump_json()
