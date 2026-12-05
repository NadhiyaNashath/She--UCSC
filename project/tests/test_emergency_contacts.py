"""Contact API integration with mocked Supabase HTTP, no external writes."""

import json
from uuid import UUID

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.auth import CurrentUser, get_current_user
from app.core.config import Settings, get_settings
from main import create_app

OWNER = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
CONTACT = "33333333-3333-4333-8333-333333333333"
INPUT = {"name": "Test contact", "phone": "+94771234567", "relationship": "family"}
PATH = "/emergency-contacts"
CALL_PATH = f"/sos/call-target/{CONTACT}"


@pytest.fixture
def contacts_api(monkeypatch):
    monkeypatch.setenv("APP_ENV", "test")
    calls = []
    state = {"status": 200, "rows": [{"id": CONTACT, "user_id": OWNER, "slot": 0, **INPUT}]}
    original = httpx.AsyncClient

    def handle(request):
        calls.append(request)
        assert request.url.host == "example.invalid"
        assert request.headers["apikey"] == "sb_publishable_test"
        assert request.headers["authorization"] == "Bearer test-user-token"
        if state.get("timeout"):
            raise httpx.ReadTimeout("private transport detail")
        return httpx.Response(state["status"], json=state["rows"])

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        assert kwargs["timeout"] == 10.0
        return original(**kwargs, transport=httpx.MockTransport(handle))

    monkeypatch.setattr("app.core.db.httpx.AsyncClient", client)
    settings = Settings(_env_file=None, app_env="test", supabase_url="https://example.invalid",
                        supabase_publishable_key="sb_publishable_test")
    app = create_app()
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_current_user] = lambda: CurrentUser(
        id=UUID(OWNER), email="traveller@example.invalid", role="traveller")
    with TestClient(app, headers={"Authorization": "Bearer test-user-token"}) as api:
        yield api, calls, state, settings


def test_list_matches_frontend_and_is_private(contacts_api):
    api, calls, _, _ = contacts_api
    response = api.get(PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == [{"id": CONTACT, "slot": 0, **INPUT}]
    assert calls[0].url.path == "/rest/v1/emergency_contacts"
    assert calls[0].url.params["user_id"] == f"eq.{OWNER}"
    assert calls[0].url.params["order"] == "slot.asc"


def test_sos_resolves_saved_call_target_without_writes_or_location(contacts_api):
    api, calls, _, _ = contacts_api
    response = api.get(CALL_PATH)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"contact_id": CONTACT, "name": INPUT["name"], "phone": INPUT["phone"]}
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "GET"
    assert request.url.path == "/rest/v1/emergency_contacts"
    assert request.url.params["id"] == f"eq.{CONTACT}"
    assert request.url.params["user_id"] == f"eq.{OWNER}"
    assert request.content == b""


def test_sos_missing_or_unowned_target_is_not_found(contacts_api):
    api, _, state, _ = contacts_api
    state["rows"] = []  # RLS hides a different user's contact just like a missing row.
    response = api.get(CALL_PATH)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("changes", [
    {"user_id": OTHER}, {"id": OTHER}, {"phone": "tel:119"}, {"phone": "0771234567"},
    {"phone": "+94771234567;123"}, {"name": ""},
])
def test_sos_rejects_malformed_or_different_contact(contacts_api, changes):
    api, _, state, _ = contacts_api
    state["rows"][0].update(changes)
    response = api.get(CALL_PATH)
    assert response.status_code == 503
    assert INPUT["phone"] not in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("status", [302, 401, 403, 500])
def test_sos_storage_failure_is_sanitized_without_retry(contacts_api, status):
    api, calls, state, _ = contacts_api
    state.update(status=status, rows={"message": "private-provider-detail"})
    response = api.get(CALL_PATH)
    assert response.status_code == 503
    assert "private-provider-detail" not in response.text
    assert len(calls) == 1


def test_sos_timeout_never_claims_call_was_placed(contacts_api):
    api, _, state, _ = contacts_api
    state["timeout"] = True
    assert api.get(CALL_PATH).status_code == 503


def test_sos_requires_bearer_and_valid_contact_identifier(contacts_api, monkeypatch):
    api, calls, _, _ = contacts_api
    assert api.get("/sos/call-target/not-a-uuid").status_code == 422
    assert calls == []
    del api.app.dependency_overrides[get_current_user]
    api.headers.pop("Authorization")
    assert api.get(CALL_PATH).status_code == 401
    monkeypatch.setenv("APP_ENV", "dev")
    assert api.get(CALL_PATH, headers={"X-Dev-Role": "traveller"}).status_code == 401
    assert calls == []


def test_add_uses_atomic_allocation_and_session_owner(contacts_api):
    api, calls, _, _ = contacts_api
    response = api.post(PATH, json={**INPUT, "name": " Test contact "})
    assert response.status_code == 201
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"id": CONTACT, "slot": 0, **INPUT}
    assert calls[0].url.path == "/rest/v1/rpc/add_emergency_contact"
    assert json.loads(calls[0].content) == {f"p_{key}": value for key, value in INPUT.items()}


def test_optional_relationship_is_omitted_from_response(contacts_api):
    api, calls, state, _ = contacts_api
    state["rows"][0]["relationship"] = None
    response = api.post(PATH, json={"name": INPUT["name"], "phone": INPUT["phone"]})
    assert response.status_code == 201
    assert "relationship" not in response.json()
    assert json.loads(calls[0].content)["p_relationship"] is None


@pytest.mark.parametrize("changes", [
    {"name": " "}, {"name": "x" * 61}, {"phone": "0771234567"},
    {"relationship": "unknown"}, {"user_id": OTHER}, {"slot": 0},
])
def test_invalid_input_is_private_and_never_stored(contacts_api, changes):
    api, calls, _, _ = contacts_api
    response = api.post(PATH, json={**INPUT, **changes})
    assert response.status_code == 422
    assert INPUT["phone"] not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert calls == []


def test_contact_limit_and_provider_failure(contacts_api):
    api, _, state, _ = contacts_api
    state.update(status=409, rows={"message": "private SQL"})
    assert api.post(PATH, json=INPUT).status_code == 409
    state["status"] = 500
    response = api.get(PATH)
    assert response.status_code == 503
    assert "private SQL" not in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("changes", [{"user_id": OTHER}, {"slot": 5}, {"slot": "0"}, {"id": "bad"}])
def test_storage_must_return_valid_owned_contacts(contacts_api, changes):
    api, _, state, _ = contacts_api
    state["rows"][0].update(changes)
    response = api.get(PATH)
    assert response.status_code == 503
    assert INPUT["phone"] not in response.text


def test_timeout_fails_without_leaking_details(contacts_api):
    api, calls, state, _ = contacts_api
    state["timeout"] = True
    response = api.post(PATH, json=INPUT)
    assert response.status_code == 503
    assert "private" not in response.text
    assert len(calls) == 1  # No retry of a write that may already have committed.


def test_missing_auth_is_rejected_before_storage(contacts_api):
    api, calls, _, _ = contacts_api
    del api.app.dependency_overrides[get_current_user]
    api.headers.pop("Authorization")
    for method in (api.get, api.post):
        assert method(PATH).status_code == 401
    assert calls == []


def test_dev_header_cannot_access_contact_storage(contacts_api, monkeypatch):
    api, calls, _, _ = contacts_api
    del api.app.dependency_overrides[get_current_user]
    monkeypatch.setenv("APP_ENV", "dev")
    api.headers.pop("Authorization")
    assert api.get(PATH, headers={"X-Dev-Role": "traveller"}).status_code == 401
    assert calls == []


@pytest.mark.parametrize("url", [None, "http://example.invalid", "https://example.invalid/path",
                                  "https://user:pass@example.invalid", "https://example.invalid:bad"])
def test_invalid_storage_configuration_fails_closed(contacts_api, url):
    api, calls, _, settings = contacts_api
    settings.supabase_url = url
    assert api.get(PATH).status_code == 503
    assert calls == []


ITEM = f"{PATH}/{CONTACT}"
CHANGES = [("PATCH", ITEM), ("DELETE", ITEM), ("POST", f"{ITEM}/primary")]


def test_update_replaces_details_for_the_session_owner(contacts_api):
    api, calls, _, _ = contacts_api
    response = api.patch(ITEM, json={**INPUT, "name": " Test contact "})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.json() == {"id": CONTACT, "slot": 0, **INPUT}
    assert calls[0].url.path == "/rest/v1/rpc/update_emergency_contact"
    assert json.loads(calls[0].content) == {
        "p_id": CONTACT, **{f"p_{key}": value for key, value in INPUT.items()}}


@pytest.mark.parametrize("method,path,function", [
    ("DELETE", ITEM, "remove_emergency_contact"),
    ("POST", f"{ITEM}/primary", "make_primary_emergency_contact"),
])
def test_remove_and_make_primary_return_no_body(contacts_api, method, path, function):
    api, calls, _, _ = contacts_api
    response = api.request(method, path)
    assert response.status_code == 204
    assert response.content == b""
    assert response.headers["cache-control"] == "no-store"
    assert calls[0].url.path == f"/rest/v1/rpc/{function}"
    assert json.loads(calls[0].content) == {"p_id": CONTACT}


@pytest.mark.parametrize("method,path", CHANGES)
def test_changing_a_missing_or_unowned_contact_is_not_found(contacts_api, method, path):
    api, _, state, _ = contacts_api
    state["rows"] = []
    response = api.request(method, path, json=INPUT if method == "PATCH" else None)
    assert response.status_code == 404
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("method,path", CHANGES)
@pytest.mark.parametrize("status", [404, 409, 500])
def test_change_failure_is_sanitized_without_retry(contacts_api, method, path, status):
    # 404 from the Data API means migration 019 has not been applied.
    api, calls, state, _ = contacts_api
    state.update(status=status, rows={"message": "private SQL"})
    response = api.request(method, path, json=INPUT if method == "PATCH" else None)
    assert response.status_code == 503
    assert "private SQL" not in response.text
    assert len(calls) == 1


@pytest.mark.parametrize("changes", [{"user_id": OTHER}, {"id": OTHER}])
def test_change_must_return_the_requested_owned_contact(contacts_api, changes):
    api, _, state, _ = contacts_api
    state["rows"][0].update(changes)
    assert api.delete(ITEM).status_code == 503


def test_changes_reject_bad_input_and_missing_auth(contacts_api):
    api, calls, _, _ = contacts_api
    assert api.patch(ITEM, json={**INPUT, "slot": 0}).status_code == 422
    assert api.delete(f"{PATH}/not-a-uuid").status_code == 422
    del api.app.dependency_overrides[get_current_user]
    api.headers.pop("Authorization")
    for method, path in CHANGES:
        body = INPUT if method == "PATCH" else None
        assert api.request(method, path, json=body).status_code == 401
    assert calls == []
