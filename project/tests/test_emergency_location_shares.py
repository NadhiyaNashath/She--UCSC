"""HTTP contracts, token privacy, ownership and expiry; SQL is tested separately."""

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.auth import CurrentUser, get_current_user
from app.core.config import Settings, get_settings
from app.core.logging import PrivateShareAccessFilter
from main import create_app

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
TOKEN = "A" * 43
PATH = "/emergency-location-shares"
FIX = {"position": {"latitude": 6.9, "longitude": 79.8}, "accuracy_m": 12}


@pytest.fixture
def shares_api(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    now = datetime.now(UTC)
    row = {"user_id": OWNER, "share_id": TOKEN, "latitude": 6.9, "longitude": 79.8,
           "accuracy_m": 12, "updated_at": now.isoformat(),
           "expires_at": (now + timedelta(minutes=30)).isoformat(), "country": "LK", "region": None}
    state = {"rows": [row], "status": 200}
    calls = []
    original = httpx.AsyncClient

    def handle(request):
        calls.append(request)
        assert request.url.host == "example.invalid"
        assert request.headers["apikey"] == "sb_publishable_test"
        if state.get("timeout"):
            raise httpx.ReadTimeout("private-provider-detail")
        if state.get("bad_json"):
            return httpx.Response(200, content=b"not JSON")
        return httpx.Response(state["status"], json=state["rows"])

    def client(**kwargs):
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False
        return original(**kwargs, transport=httpx.MockTransport(handle))

    monkeypatch.setattr("app.core.db.httpx.AsyncClient", client)
    settings = Settings(_env_file=None, app_env="test", supabase_url="https://example.invalid",
                        supabase_publishable_key="sb_publishable_test", report_purge_enabled=False)
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=UUID(OWNER), email="test@example.invalid", role="traveller")
    with TestClient(app, headers={"Authorization": "Bearer test-user-token"}) as api:
        yield api, calls, state


def private(response):
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "noindex" in response.headers["x-robots-tag"]


def test_start_uses_user_identity_and_returns_only_public_view(shares_api):
    api, calls, _ = shares_api
    response = api.post(PATH, json=FIX)
    assert response.status_code == 201
    private(response)
    assert set(response.json()) == {"share_id", "position", "accuracy_m", "updated_at", "expires_at"}
    assert response.json()["position"] == FIX["position"]
    assert OWNER not in response.text
    assert calls[0].url.path == "/rest/v1/rpc/start_emergency_location_share"
    assert calls[0].headers["authorization"] == "Bearer test-user-token"
    payload = json.loads(calls[0].content)
    assert re.fullmatch(r"[A-Za-z0-9_-]{43}", payload.pop("p_share_id"))
    assert payload == {"p_latitude": 6.9, "p_longitude": 79.8, "p_accuracy_m": 12}


def test_public_read_needs_only_capability_and_forwards_no_user_credentials(shares_api):
    api, calls, _ = shares_api
    del api.app.dependency_overrides[get_current_user]
    api.headers.pop("Authorization")
    response = api.get(f"{PATH}/{TOKEN}")
    assert response.status_code == 200
    private(response)
    assert OWNER not in response.text
    assert "authorization" not in calls[0].headers
    assert calls[0].url.path == "/rest/v1/rpc/read_emergency_location_share"
    assert json.loads(calls[0].content) == {"p_share_id": TOKEN}


def test_public_read_never_forwards_even_a_supplied_bearer(shares_api):
    api, calls, _ = shares_api
    assert api.get(f"{PATH}/{TOKEN}").status_code == 200
    assert "authorization" not in calls[0].headers


def test_owner_update_and_delete_match_mobile_adapter(shares_api):
    api, calls, state = shares_api
    response = api.patch(f"{PATH}/{TOKEN}", json=FIX)
    assert response.status_code == 200
    private(response)
    assert calls[0].url.path == "/rest/v1/rpc/update_emergency_location_share"
    assert json.loads(calls[0].content)["p_share_id"] == TOKEN
    state["rows"] = [{"share_id": TOKEN}]
    response = api.delete(f"{PATH}/{TOKEN}")
    assert response.status_code == 204 and response.content == b""
    private(response)
    assert calls[1].url.path == "/rest/v1/rpc/end_emergency_location_share"
    assert calls[1].headers["authorization"] == "Bearer test-user-token"


@pytest.mark.parametrize("method,path,body", [
    ("POST", PATH, FIX), ("PATCH", f"{PATH}/{TOKEN}", FIX), ("DELETE", f"{PATH}/{TOKEN}", None),
])
def test_owner_operations_reject_missing_bearer_and_dev_identity(shares_api, monkeypatch, method, path, body):
    api, calls, _ = shares_api
    del api.app.dependency_overrides[get_current_user]
    api.headers.pop("Authorization")
    response = api.request(method, path, json=body)
    assert response.status_code == 401
    private(response)
    monkeypatch.setenv("APP_ENV", "dev")
    assert api.request(method, path, json=body, headers={"X-Dev-Role": "traveller"}).status_code == 401
    assert calls == []


@pytest.mark.parametrize("body", [
    {**FIX, "user_id": OTHER}, {**FIX, "expires_at": "2099-01-01"},
    {**FIX, "share_id": TOKEN}, {**FIX, "accuracy_m": -1}, {**FIX, "accuracy_m": 100001},
    {**FIX, "accuracy_m": "12"}, {**FIX, "accuracy_m": True},
    {**FIX, "position": {"latitude": 91, "longitude": 80}},
    {**FIX, "position": {"latitude": 6, "longitude": -181}},
    {**FIX, "position": {"latitude": True, "longitude": 80}},
    {**FIX, "position": {"latitude": 6, "longitude": 80, "owner": OWNER}},
])
def test_invalid_fixes_do_not_reach_storage_or_echo_private_input(shares_api, body):
    api, calls, _ = shares_api
    response = api.post(PATH, json=body)
    assert response.status_code == 422
    private(response)
    assert TOKEN not in response.text and OWNER not in response.text
    assert calls == []


@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
def test_invalid_tokens_are_unavailable_without_storage_access(shares_api, method):
    api, calls, _ = shares_api
    response = api.request(method, PATH + "/short-token", **({"json": FIX} if method == "PATCH" else {}))
    assert response.status_code == 404
    private(response)
    assert calls == []


@pytest.mark.parametrize("method", ["GET", "PATCH", "DELETE"])
def test_missing_expired_or_unowned_share_has_same_response(shares_api, method):
    api, _, state = shares_api
    state["rows"] = []
    response = api.request(method, f"{PATH}/{TOKEN}", **({"json": FIX} if method == "PATCH" else {}))
    assert response.status_code == 404
    private(response)


def test_owner_response_cannot_contain_another_users_share(shares_api):
    api, _, state = shares_api
    state["rows"][0]["user_id"] = OTHER
    response = api.post(PATH, json=FIX)
    assert response.status_code == 503
    assert OTHER not in response.text and TOKEN not in response.text


@pytest.mark.parametrize("changes", [
    {"share_id": "B" * 43}, {"latitude": 91}, {"accuracy_m": -1}, {"accuracy_m": "12"},
    {"expires_at": "2099-01-01T00:00:00Z"}, {"updated_at": "not-a-date"},
])
def test_malformed_or_different_public_response_is_rejected(shares_api, changes):
    api, _, state = shares_api
    state["rows"][0].update(changes)
    response = api.get(f"{PATH}/{TOKEN}")
    assert response.status_code == 503
    assert TOKEN not in response.text


def test_server_enforces_expiry_even_if_storage_returns_an_old_row(shares_api):
    api, _, state = shares_api
    state["rows"][0].update(updated_at=(datetime.now(UTC) - timedelta(minutes=2)).isoformat(),
                            expires_at=(datetime.now(UTC) - timedelta(minutes=1)).isoformat())
    assert api.get(f"{PATH}/{TOKEN}").status_code == 404


@pytest.mark.parametrize("status", [302, 401, 403, 409, 500, 503])
def test_provider_errors_are_sanitized_and_not_retried(shares_api, status):
    api, calls, state = shares_api
    state.update(status=status, rows={"message": "private-provider-detail"})
    response = api.post(PATH, json=FIX)
    assert response.status_code == 503
    private(response)
    assert "private-provider-detail" not in response.text
    assert len(calls) == 1


@pytest.mark.parametrize("failure", ["timeout", "bad_json"])
def test_transport_or_json_failure_is_private(shares_api, failure):
    api, calls, state = shares_api
    state[failure] = True
    response = api.get(f"{PATH}/{TOKEN}")
    assert response.status_code == 503
    assert "private-provider-detail" not in response.text
    assert len(calls) == 1


def test_recipient_page_is_public_private_and_separate_from_journey_tracking(shares_api):
    api, calls, _ = shares_api
    api.headers.pop("Authorization")
    response = api.get(f"/track/emergency/{TOKEN}")
    assert response.status_code == 200
    private(response)
    assert TOKEN not in response.text and OWNER not in response.text
    assert "Shared emergency location" in response.text
    assert "Updates paused" in response.text
    nonce = re.search(r"script-src 'nonce-([^']+)'", response.headers["content-security-policy"]).group(1)
    assert f'<script nonce="{nonce}">' in response.text
    assert '__NONCE__' not in response.text
    assert api.get("/track/emergency/not-valid").status_code == 404
    assert api.get("/track/stub-token").status_code == 404  # journey tracking, a separate route
    assert calls == []


@pytest.mark.parametrize("method", ["PATCH", "DELETE"])
def test_cors_allows_owner_updates_and_stop(shares_api, method):
    api, _, _ = shares_api
    response = api.options(f"{PATH}/{TOKEN}", headers={"Origin": "http://localhost:5173",
        "Access-Control-Request-Method": method, "Access-Control-Request-Headers": "authorization,content-type"})
    assert response.status_code == 200


def test_tracking_tokens_and_query_values_are_redacted_in_access_logs():
    for path in (f"{PATH}/{TOKEN}", f"/track/emergency/{TOKEN}?latitude=6.9&longitude=79.8"):
        record = logging.LogRecord("uvicorn.access", logging.INFO, "test", 1,
            '%s - "%s %s HTTP/%s" %d', ("127.0.0.1", "GET", path, "1.1", 200), None)
        assert PrivateShareAccessFilter().filter(record)
        assert TOKEN not in record.getMessage()
        assert "latitude" not in record.getMessage()
        assert "[redacted]" in record.getMessage()
