"""No live database calls: verify the integrity loader reads scoped safe fields only."""

from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from app.agents.integrity import history
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.duplicates import MAX_CANDIDATES
from app.shared.schemas.case_record import CaseRecord, ReportRecord
from app.shared.schemas.reporting import PreparedText

CURRENT = "11111111-1111-4111-8111-111111111111"
PREVIOUS = "22222222-2222-4222-8222-222222222222"
TEXT = "Someone followed me near a fictional bus stop."


def row(identifier=CURRENT, **fields):
    return {"id": identifier, "country": "lk", "region": "western", "status": "received",
        "received_at": "2026-11-27T12:00:00Z", "redacted_source_text": TEXT,
        "incident_date": "2026-11-27", "incident_clock_time": None, "incident_timezone": None,
        "location_kind": "coarse_point", "grid_id": "fictional-grid-1", "district_id": None, **fields}


def report():
    return ReportRecord(id=CURRENT, country="lk", region="western", redacted_text=TEXT)


def mock_database(monkeypatch, current=None, previous=None):
    def query(rows):
        result = Mock()
        for method in ("select", "eq", "neq", "lte", "order", "limit"):
            getattr(result, method).return_value = result
        result.execute.return_value = SimpleNamespace(data=rows)
        return result
    current_query = query([row()] if current is None else current)
    history_query = query([row(PREVIOUS)] if previous is None else previous)
    client = Mock()
    client.table.side_effect = [current_query, history_query]
    factory = Mock(return_value=client)
    monkeypatch.setattr(history, "get_admin_client", factory)
    return factory, client, current_query, history_query


def test_loader_is_read_only_and_never_selects_identity_or_raw_location(monkeypatch):
    _, client, current_query, history_query = mock_database(monkeypatch)
    context = history.load_duplicate_context(report())
    assert context.current.id == CURRENT and context.previous_reports[0].id == PREVIOUS
    assert client.table.call_args_list == [call("reports"), call("reports")]
    selected = set(history_query.select.call_args.args[0].split(","))
    assert selected == set(history._FIELDS.split(","))
    assert not selected.intersection({"user_id", "owner_hash", "nic", "email", "raw_text",
        "centroid_latitude", "centroid_longitude"})
    assert "english_text" in selected
    assert call("country", "lk") in current_query.eq.call_args_list
    assert call("region", "western") in history_query.eq.call_args_list
    assert call("status", "received") in history_query.eq.call_args_list
    history_query.neq.assert_called_once_with("id", CURRENT)
    history_query.lte.assert_called_once_with("received_at", "2026-11-27T12:00:00Z")
    history_query.limit.assert_called_once_with(MAX_CANDIDATES + 1)
    for method in ("insert", "update", "delete", "upsert", "rpc"):
        getattr(client, method).assert_not_called()
        getattr(current_query, method).assert_not_called()
        getattr(history_query, method).assert_not_called()


def test_default_integrity_agent_uses_the_read_only_loader(monkeypatch):
    mock_database(monkeypatch)
    case = CaseRecord(id="case-1", country="lk", region="western", report=report())
    message = IntegrityAgent().run(case)
    assert message.content.reason == "POSSIBLE_DUPLICATE"
    assert not message.content.request_reanalysis


def test_non_database_scaffold_id_never_initializes_a_client(monkeypatch):
    factory = Mock()
    monkeypatch.setattr(history, "get_admin_client", factory)
    assert history.load_duplicate_context(report().model_copy(update={"id": "stub-report"})) is None
    factory.assert_not_called()


def test_missing_or_withdrawn_current_report_is_not_assumed_to_have_no_matches(monkeypatch):
    _, _, _, history_query = mock_database(monkeypatch, current=[])
    assert history.load_duplicate_context(report()) is None
    history_query.execute.assert_not_called()


def test_bounded_search_discloses_truncation(monkeypatch):
    previous = [row(str(i).zfill(8) + "-2222-4222-8222-222222222222") for i in range(MAX_CANDIDATES + 1)]
    mock_database(monkeypatch, previous=previous)
    context = history.load_duplicate_context(report())
    assert len(context.previous_reports) == MAX_CANDIDATES
    assert context.candidates_truncated


@pytest.mark.parametrize("current,previous", [({}, []), ([row(), row()], []), ([row()], {}),
                                            ([row()], [row(PREVIOUS, status="invalid")])])
def test_bad_storage_responses_fail_without_diagnostics_in_agent_output(monkeypatch, current, previous):
    mock_database(monkeypatch, current=current, previous=previous)
    case = CaseRecord(id="case-1", country="lk", region="western", report=report())
    assert IntegrityAgent().run(case).content.reason == "DUPLICATE_CHECK_UNAVAILABLE"


def test_complete_known_time_metadata_is_converted_with_its_timezone(monkeypatch):
    monkeypatch.setattr(history, "ZoneInfo", lambda name: timezone(timedelta(hours=5, minutes=30)))
    snapshot = history._snapshot(row(incident_clock_time="10:00:00", incident_timezone="Asia/Colombo"))
    assert snapshot.incident_at.astimezone(UTC) == datetime(2026, 11, 27, 4, 30, tzinfo=UTC)


def test_unknown_timezone_uses_only_known_date(monkeypatch):
    def missing(name):
        raise history.ZoneInfoNotFoundError(name)
    monkeypatch.setattr(history, "ZoneInfo", missing)
    snapshot = history._snapshot(row(incident_clock_time="10:00:00", incident_timezone="Unknown/Zone"))
    assert snapshot.incident_at is None
    assert snapshot.incident_date.isoformat() == "2026-11-27"


def test_district_reports_are_not_converted_into_grid_points():
    snapshot = history._snapshot(row(location_kind="district", grid_id=None, district_id="fictional-district"))
    assert snapshot.grid_id is None and snapshot.district_id == "fictional-district"


def test_loader_uses_saved_prepared_translation_to_flag_a_sinhala_english_twin(monkeypatch):
    prepared = PreparedText(
        redacted_source_text="ඊයේ බස් නැවතුම අසලදී කෙනෙක් මා පසුපස ආවා.",
        english_text=TEXT, language="si", language_source="detected", translation_status="translated")
    _, _, current_query, previous_query = mock_database(monkeypatch,
        current=[row(redacted_source_text=prepared.redacted_source_text, english_text=prepared.english_text)],
        previous=[row(PREVIOUS, english_text=TEXT)])
    case = CaseRecord(id="case-1", country="lk", region="western", report=ReportRecord(
        id=CURRENT, country="lk", region="western", redacted_text=prepared.redacted_source_text))
    before = case.model_dump_json()
    message = IntegrityAgent().run(case)
    assert message.content.reason == "POSSIBLE_DUPLICATE"
    assert not message.content.passed and not message.content.request_reanalysis
    assert case.model_dump_json() == before
    assert TEXT not in message.model_dump_json()
    for query in (current_query, previous_query):
        assert "english_text" in query.select.call_args.args[0].split(",")
        query.update.assert_not_called()
        query.delete.assert_not_called()
