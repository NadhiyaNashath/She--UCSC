"""Owner D: API contracts, stateless behavior, auth, and infrastructure seams."""

from collections.abc import Iterator
from io import StringIO
import logging
from unittest.mock import Mock

import httpx
import pytest
from fastapi import BackgroundTasks
from fastapi.testclient import TestClient

from app.agents.base import Agent
from app.core.db import JobPayload, enqueue_job, get_db_client
from app.core.logging import JsonFormatter, configure_logging
from main import create_app


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("APP_ENV", "dev")
    with TestClient(create_app()) as connection:
        yield connection


SCOPE = {"country": "lk", "region": "stub-region"}
POINT = {"lat": 7.87, "lng": 80.77}
ENDPOINTS: list[tuple[str, str, dict[str, object] | None]] = [
    ("GET", "/", None), ("GET", "/health", None), ("GET", "/config/country/lk", None),
    ("POST", "/sos/trigger", {**SCOPE, "location": POINT}),
    ("GET", "/sos/nearby-police", None), ("GET", "/sos/emergency-numbers", None),
    ("POST", "/reports/stub-id/consent", {**SCOPE, "consent": True}),
]
@pytest.mark.parametrize("method,path,payload", ENDPOINTS)
def test_all_stub_endpoints(
    client: TestClient, method: str, path: str, payload: dict[str, object] | None,
) -> None:
    response = client.request(method, path, json=payload, headers={"X-Dev-Role": "officer"})
    assert response.status_code == 200, response.text
    assert response.json()["stub"] is True
    assert response.headers["x-request-id"]


def test_followup_requires_sign_in_and_is_not_available_yet(client: TestClient) -> None:
    body = {**SCOPE, "text": "Fictional follow-up."}
    assert client.post("/reports/stub-id/followup", json=body).status_code == 401
    assert client.post("/reports/stub-id/followup", json=body, headers={"X-Dev-Role": "officer"}).status_code == 403
    response = client.post("/reports/stub-id/followup", json=body, headers={"X-Dev-Role": "traveller"})
    assert response.status_code == 501 and "stub" not in response.json()


def test_preserved_health_root_and_docs(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "healthy", "stub": True}
    assert client.get("/").json()["message"] == "SafeStep API is running!"
    assert client.get("/docs").status_code == 200
    specification = client.get("/openapi.json").json()
    assert "/auth/signup" in specification["paths"]
    assert "/auth/me" in specification["paths"]
    assert "/reports/prepare" in specification["paths"]
    assert set(specification["paths"]["/reports/history"]) == {"post"}
    assert "/reports/transcribe" in specification["paths"]
    assert "/health/support-resources" in specification["paths"]
    assert set(specification["paths"]["/reports/{report_id}/guidance"]) == {"get"}
    assert set(specification["paths"]["/emergency-contacts"]) == {"get", "post"}
    assert set(specification["paths"]["/sos/call-target/{contact_id}"]) == {"get"}
    assert set(specification["paths"]["/emergency-location-shares"]) == {"post"}
    assert set(specification["paths"]["/emergency-location-shares/{share_id}"]) == {"get", "patch", "delete"}
    # Includes the intentional support-resource health, report-guidance and whole-country authority GETs.
    assert {"/authority/all/cases", "/authority/all/hotspots"} <= specification["paths"].keys()
    assert set(specification["paths"]["/reports/{report_id}/followups"]) == {"get"}
    assert set(specification["paths"]["/reports/{report_id}/followups/answers"]) == {"post"}
    assert sum(len(operations) for operations in specification["paths"].values()) == 49
    route_input = specification["components"]["schemas"]["RoutesRequest"]["properties"]
    assert {"from", "to", "mode"} <= route_input.keys()


CASE = "00000000-0000-4000-8000-000000000001"


@pytest.mark.parametrize("path", ["/authority/cases", f"/authority/cases/{CASE}", "/authority/hotspots", "/authority/actions"])
def test_authority_get_guards(client: TestClient, path: str, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"X-Dev-Role": "traveller"}).status_code == 403
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get(path, headers={"X-Dev-Role": "officer"}).status_code == 401


def test_authority_action_guard_and_reason(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    path = f"/authority/cases/{CASE}/actions"
    valid = {"decision": "confirm", "reason": "Fictional reason"}
    assert client.post(path, json=valid).status_code == 401
    headers = {"X-Dev-Role": "officer", "Idempotency-Key": CASE}
    # Rejected before any storage access: missing/blank reason, no decision, or caller-chosen scope.
    for payload in ({"decision": "confirm"}, {**valid, "reason": ""}, {**valid, "reason": "   "},
                    {"reason": "Fictional reason"}, {**valid, **SCOPE}):
        assert client.post(path, json=payload, headers=headers).status_code == 422
    monkeypatch.setenv("APP_ENV", "staging")
    assert client.post(path, json=valid, headers=headers).status_code == 401


def test_validation_and_identity_rejection(client: TestClient) -> None:
    assert client.post("/journeys/routes", json={"from": POINT, "to": POINT, "mode": "fly"}).status_code == 422
    for field in ("reporter_id", "nic", "name"):
        assert client.post("/reports", json={"country": "lk", "region": "western", "preparation_id": "00000000-0000-4000-8000-000000000001", "source_revision": 1, "subject": "me", "consent_notice_version": "v1", "notice_locale": "en", field: "fictional"}, headers={"X-Dev-Role": "traveller"}).status_code == 422


def test_request_ids_cors_and_no_report_reflection(client: TestClient) -> None:
    first, second = client.get("/health"), client.get("/health")
    assert first.headers["x-request-id"] != second.headers["x-request-id"]
    response = client.options("/health", headers={
        "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET",
    })
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    response = client.post("/reports", json={"extra": "STUB private fictional text"}, headers={"X-Dev-Role": "traveller"})
    assert response.status_code == 422
    assert "private fictional text" not in response.text


def test_stateless_tracking(client: TestClient) -> None:
    # Owner A: an unknown token is never resolvable, and a location post for a
    # journey that does not exist neither creates one nor changes that answer.
    before = client.get("/track/unknown-token-000000000000")
    assert client.post("/journeys/unknown-id/location", json={"location": POINT},
                       headers={"X-Dev-Role": "traveller"}).status_code == 404
    after = client.get("/track/unknown-token-000000000000")
    assert before.status_code == after.status_code == 404 and before.json() == after.json()


@pytest.mark.asyncio
async def test_job_runs_only_when_background_tasks_execute(monkeypatch: pytest.MonkeyPatch) -> None:
    worker = Mock()
    monkeypatch.setattr("app.core.db._run_report_analysis_job", worker)
    background = BackgroundTasks()
    report_id = "00000000-0000-4000-8000-000000000032"
    receipt = enqueue_job("report_analysis", JobPayload(report_id=report_id, **SCOPE), background)
    assert receipt.status == "best_effort_scheduled"
    worker.assert_not_called()
    await background()
    worker.assert_called_once()
    payload = JobPayload.model_validate_json(worker.call_args.args[1])
    assert str(payload.report_id) == report_id


@pytest.mark.asyncio
async def test_async_health_and_no_agent_in_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    # All current agents call this seam; fail if any endpoint tries to execute one.
    monkeypatch.setattr(Agent, "_message", Mock(side_effect=AssertionError("Agent ran in request")))
    monkeypatch.setenv("APP_ENV", "dev")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app()), base_url="http://stub") as client:
        assert (await client.get("/health")).status_code == 200
        assert (await client.post("/journeys/routes", json={"from": POINT, "to": POINT, "mode": "drive"})).status_code == 200


def test_db_factory_is_only_a_descriptor() -> None:
    assert get_db_client().model_dump() == {"stub": True, "backend": "supabase"}
    assert get_db_client("postgres").backend == "postgres"


def test_logger_recovers_from_closed_capture_stream(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(JsonFormatter())
    stream.close()
    logger = logging.getLogger("safestep")
    monkeypatch.setattr(logger, "handlers", [handler])
    configure_logging("INFO")
    configure_logging("INFO")
    assert len(logger.handlers) == 1
    assert logger.handlers[0] is not handler
    logger.info("STUB: logger lifecycle check")
    captured = capsys.readouterr()
    assert '"message": "STUB: logger lifecycle check"' in captured.err
    assert "Logging error" not in captured.err
