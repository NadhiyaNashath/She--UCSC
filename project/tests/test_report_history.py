"""Owner history uses private ownership, validated cursors and no write operations."""
import base64
import json
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.modules.reports import router
from app.modules.reports.repository import ReportRepositoryError
from app.shared.schemas.reporting import ReportHistoryRequest, ReportHistoryResponse
from main import create_app
from test_reporting_repository import setup  # noqa: F401 - shared offline DB fixture


def item(number=3, **updates):
    return {
        "report_id": str(UUID(int=number)), "reference_code": "SS-FICTIONAL",
        "country": "lk", "region": "test-region", "received_at": "2026-11-28T10:00:00Z",
        "status": "received", "redacted_source_text": "Fictional incident near [PHONE_1].",
        "analysis_state": None, "integrity_state": None, "severity": None, **updates,
    }


def test_history_pagination_and_server_derived_owner(setup):
    repository, client = setup
    client.results = [{"items": [item(3), item(2), item(1)]}]
    first = repository.list_owned_reports(ReportHistoryRequest(limit=2))
    assert [row.report_id.int for row in first.items] == [3, 2]
    assert first.next_cursor
    name, args = client.calls[0]
    assert name == "list_owned_reports"
    assert args == {"p_owner_hash": repository._owner, "p_limit": 3,
                    "p_before_received_at": None, "p_before_id": None}
    assert len(args["p_owner_hash"]) == 64
    client.results = [{"items": [item(1, status="withdrawn", integrity_state="cancelled")]}]
    second = repository.list_owned_reports(ReportHistoryRequest(limit=2, cursor=first.next_cursor))
    assert second.next_cursor is None
    assert second.items[0].status == "withdrawn"
    assert client.calls[1][1]["p_before_id"] == str(UUID(int=2))
    assert client.calls[1][1]["p_before_received_at"] == "2026-11-28T10:00:00+00:00"
    assert client.reads == []


@pytest.mark.parametrize("value", ["!", "e30", "W10", "bnVsbA", base64.urlsafe_b64encode(
    json.dumps(["not-a-date", str(UUID(int=1))]).encode()).decode()])
def test_bad_history_cursor_never_reaches_database(setup, value):
    repository, client = setup
    with pytest.raises(ReportRepositoryError) as error:
        repository.list_owned_reports(ReportHistoryRequest(cursor=value))
    assert error.value.code == "repository_invalid_input"
    assert client.calls == []


@pytest.mark.parametrize("payload", [{"owner_hash": "a" * 64}, {"user_id": str(UUID(int=1))},
                                      {"limit": 0}, {"limit": 51}, {"limit": True}, {"limit": "2"}])
def test_history_payload_cannot_select_another_owner(payload):
    with pytest.raises(ValidationError):
        ReportHistoryRequest.model_validate(payload)


def test_empty_history_and_unexpected_private_fields(setup):
    repository, client = setup
    client.results = [{"items": []}]
    assert repository.list_owned_reports(ReportHistoryRequest()).model_dump() == {"items": [], "next_cursor": None}
    client.results = [{"items": [item(owner_hash="private-owner")]}]
    with pytest.raises(ReportRepositoryError):
        repository.list_owned_reports(ReportHistoryRequest())


@pytest.mark.parametrize("status", ["received", "escalated", "in_review", "info_requested", "confirmed", "dismissed", "withdrawn"])
def test_history_returns_saved_status_and_severity(setup, status):
    repository, client = setup
    client.results = [{"items": [item(status=status, severity="high")]}]
    result = repository.list_owned_reports(ReportHistoryRequest())
    assert result.items[0].status == status
    assert result.items[0].severity == "high"


@pytest.mark.parametrize("status", ["under_review", "needs_more_information", "possible_duplicate", None])
def test_history_returns_only_the_owner_facing_integrity_status(setup, status):
    repository, client = setup
    client.results = [{"items": [item(integrity_status=status)]}]
    result = repository.list_owned_reports(ReportHistoryRequest())
    assert result.items[0].integrity_status == status
    assert "flags" not in result.items[0].model_dump()


@pytest.mark.parametrize("extra", [
    {"integrity_status": "fraud"}, {"duplicate_report_id": str(UUID(int=99))},
    {"duplicate_report_text": "Someone else's private report"}, {"flags": ["possible_duplicate"]},
])
def test_history_rejects_accusatory_status_and_private_duplicate_findings(setup, extra):
    repository, client = setup
    client.results = [{"items": [item(**extra)]}]
    with pytest.raises(ReportRepositoryError):
        repository.list_owned_reports(ReportHistoryRequest())


def test_owner_history_route_auth_validation_and_no_store(monkeypatch):
    calls = []

    class Repository:
        def list_owned_reports(self, payload):
            calls.append(payload)
            return ReportHistoryResponse.model_validate({"items": [item()], "next_cursor": None})

    monkeypatch.setattr(router, "build_report_repository", lambda user: Repository())
    with TestClient(create_app()) as client:
        assert client.post("/reports/history", json={}).status_code == 401
        assert client.post("/reports/history", json={}, headers={"X-Dev-Role": "officer"}).status_code == 403
        assert calls == []
        headers = {"X-Dev-Role": "traveller"}
        assert client.post("/reports/history", json={"user_id": "other"}, headers=headers).status_code == 422
        response = client.post("/reports/history", json={}, headers=headers)
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert len(response.json()["items"]) == 1
        assert calls[0].limit == 20


def test_history_database_failure_is_safe(monkeypatch):
    def unavailable(user):
        raise RuntimeError("private database diagnostics")
    monkeypatch.setattr(router, "build_report_repository", unavailable)
    with TestClient(create_app()) as client:
        response = client.post("/reports/history", json={}, headers={"X-Dev-Role": "traveller"})
        assert response.status_code == 503
        assert "private" not in response.text
