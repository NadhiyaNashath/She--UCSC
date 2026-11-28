"""The fourth Integrity tool shares history and never changes another agent."""

from datetime import date
from unittest.mock import Mock

import pytest

from app.agents.integrity import agent as integrity_module
from app.agents.integrity import history
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.missing_information import ReportInformation
from app.shared.schemas.case_record import CaseRecord, ReportRecord
from test_integrity_duplicate_history import mock_database, report, row

TEXT = "Someone followed me near a fictional station."


def case(text=TEXT):
    return CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id="current", country="lk", region="western", redacted_text=text))


def context(information=None, **fields):
    return DuplicateContext(current=DuplicateReport(id="current", country="lk", region="western",
        redacted_text=TEXT, **fields), current_information=information)


def test_run_shares_one_history_snapshot_and_only_flags_missing_information():
    original = case()
    before = original.model_dump_json()
    loader = Mock(return_value=context(ReportInformation(
        incident_time_provided=False, approximate_location_provided=False)))
    agent = IntegrityAgent(history_loader=loader)
    message = agent.run(original)
    assert message.content.reason == "MISSING_STRUCTURED_INFORMATION"
    assert not message.content.passed and not message.content.request_reanalysis
    assert original.model_dump_json() == before
    assert TEXT not in message.model_dump_json()
    loader.assert_called_once()
    assert agent.check_missing_information(original).missing_fields == ("incident_time", "approximate_location")


def test_legacy_context_infers_presence_only_from_actual_incident_fields():
    agent = IntegrityAgent(history_loader=lambda report: context(
        incident_date=date(2026, 11, 27), district_id="district-1"))
    result = agent.check_missing_information(case())
    assert result.status == "checked" and not result.missing_fields
    unknown = IntegrityAgent(history_loader=lambda report: context())
    assert unknown.check_missing_information(case()).status == "partial"
    assert not unknown.check_missing_information(case()).missing_fields


def test_conflicting_metadata_is_unavailable():
    agent = IntegrityAgent(history_loader=lambda report: context(ReportInformation(
        incident_time_provided=False), incident_date=date(2026, 11, 27)))
    assert agent.check_missing_information(case()).status == "unavailable"
    assert agent.run(case()).content.reason == "MISSING_INFORMATION_CHECK_UNAVAILABLE"


def test_no_history_does_not_invent_missing_time_or_place():
    result = IntegrityAgent(history_loader=None).check_missing_information(case())
    assert result.status == "partial" and not result.missing_fields


@pytest.mark.parametrize("text,expected", [("", "partial"), ("Contact 0770000000", "not_checked")])
def test_privacy_preflight_and_empty_text_do_not_fetch_history(text, expected):
    loader = Mock()
    result = IntegrityAgent(history_loader=loader).check_missing_information(case(text))
    assert result.status == expected
    if not text:
        assert result.missing_fields == ("incident_description",)
    loader.assert_not_called()


def test_no_report_or_wrong_scope_does_not_fetch_history():
    loader = Mock()
    agent = IntegrityAgent(history_loader=loader)
    assert agent.check_missing_information(CaseRecord(id="case-1", country="lk", region="western")).status == "not_checked"
    original = case()
    original.region = "other"
    assert agent.check_missing_information(original).status == "unavailable"
    loader.assert_not_called()


def test_tool_or_history_failure_is_sanitized(monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("private-report-or-credential")
    agent = IntegrityAgent(history_loader=fail)
    assert agent.check_missing_information(case()).status == "unavailable"
    monkeypatch.setattr(integrity_module, "inspect_missing_information", fail)
    agent = IntegrityAgent(history_loader=lambda report: context())
    assert agent.check_missing_information(case()).status == "unavailable"
    assert agent.run(case()).content.reason == "MISSING_INFORMATION_CHECK_UNAVAILABLE"
    assert "private" not in agent.run(case()).model_dump_json()


def test_duplicate_reason_keeps_priority_over_missing_fields():
    snapshot = context(ReportInformation(incident_time_provided=False))
    snapshot = snapshot.model_copy(update={"previous_reports": (
        snapshot.current.model_copy(update={"id": "previous"}),)})
    agent = IntegrityAgent(history_loader=lambda report: snapshot)
    assert agent.check_missing_information(case()).needs_more_information
    assert agent.run(case()).content.reason == "POSSIBLE_DUPLICATE"


@pytest.mark.parametrize("fields", [
    {"incident_date": "2026-11-27"}, {"incident_clock_time": "18:30:00"},
    {"time_period": "evening"},
])
def test_loader_accepts_date_clock_or_coarse_period_as_time_presence(monkeypatch, fields):
    current = row(incident_date=None, incident_clock_time=None, time_period="unknown")
    current.update(fields)
    mock_database(monkeypatch, current=[current], previous=[])
    result = history.load_duplicate_context(report())
    assert result.current_information.incident_time_provided is True
    assert result.current_information.approximate_location_provided is True


def test_loader_confirms_absence_without_using_received_time_or_region(monkeypatch):
    current = row(incident_date=None, incident_clock_time=None, time_period="unknown",
                  location_kind=None, grid_id=None, district_id=None)
    mock_database(monkeypatch, current=[current], previous=[])
    result = history.load_duplicate_context(report())
    assert result.current_information == ReportInformation(
        incident_time_provided=False, approximate_location_provided=False)


def test_omitted_time_fields_are_unknown(monkeypatch):
    current = row(incident_date=None)
    current.pop("incident_clock_time")
    mock_database(monkeypatch, current=[current], previous=[])
    assert history.load_duplicate_context(report()).current_information.incident_time_provided is None


@pytest.mark.parametrize("fields", [
    {"time_period": "invalid"}, {"incident_clock_time": "not-a-time"},
    {"incident_clock_time": "18:30:00+05:30"},
    {"location_kind": None, "grid_id": "grid-1"},
])
def test_invalid_saved_metadata_is_not_reported_as_missing(monkeypatch, fields):
    current = row()
    current.update(fields)
    mock_database(monkeypatch, current=[current], previous=[])
    with pytest.raises(ValueError):
        history.load_duplicate_context(report())
