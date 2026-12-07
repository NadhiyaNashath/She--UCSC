"""Signup tests use mocked Supabase and fictional data; no network."""

import logging
import hmac
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier, Lock
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from supabase_auth.errors import AuthApiError

from app.modules.auth.router import admin_client
from app.core.logging import JsonFormatter
from app.modules.auth.schemas import ELIGIBILITY_ERROR
from app.modules.auth.service import ACCOUNT_CONFLICT
from app.modules.auth.service import signup
from app.modules.auth.schemas import SignupRequest
from postgrest.exceptions import APIError
from main import create_app

USER_ID = "00000000-0000-0000-0000-000000000002"
PAYLOAD = {"email": "traveller@example.com", "password": "Fictional123", "confirm_password": "Fictional123", "nic": "955501234V"}


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    client = Mock()
    client.captured_logs = StringIO()
    handler = logging.StreamHandler(client.captured_logs)
    handler.setFormatter(JsonFormatter())
    monkeypatch.setattr(logging.getLogger("safestep"), "handlers", [handler])
    client.rpc.return_value.execute.return_value.data = True
    client.auth.admin.create_user.return_value.user = SimpleNamespace(id=USER_ID, email=PAYLOAD["email"])
    tables = {"profiles": Mock(), "nic_registry": Mock()}
    client.table.side_effect = tables.__getitem__
    tables["profiles"].select.return_value.eq.return_value.limit.return_value.execute.return_value.data = [{"country": "LK"}]
    application = create_app()
    application.dependency_overrides[admin_client] = lambda: client
    with TestClient(application) as api:
        yield api, client


def test_success(setup, caplog):
    api, client = setup
    with caplog.at_level(logging.DEBUG):
        response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 201
    assert response.json() == {"id": USER_ID, "email": PAYLOAD["email"], "email_confirmation_required": True}
    attrs = client.auth.admin.create_user.call_args.args[0]
    # The account stays unconfirmed until the emailed code is entered.
    assert attrs["email_confirm"] is False
    client.auth.resend.assert_called_once_with({"type": "signup", "email": PAYLOAD["email"]})
    assert attrs["app_metadata"]["role"] == "traveller"
    assert attrs["app_metadata"]["nic_verified"] is True
    assert "nic_verified_at" in attrs["app_metadata"]
    assert "user_metadata" not in attrs
    assert PAYLOAD["nic"] not in str(client.mock_calls) + response.text + caplog.text + client.captured_logs.getvalue()
    inserted = client.table("profiles").insert.call_args.args[0]
    assert inserted == {"id": USER_ID, "nic_verified_at": attrs["app_metadata"]["nic_verified_at"]}
    registry = client.table("nic_registry").insert.call_args.args[0]
    assert registry["user_id"] == USER_ID
    assert len(registry["nic_hash"]) == 64
    assert "nic_hash" not in response.text + client.captured_logs.getvalue()


def test_confirmation_can_be_disabled_for_demos(setup, monkeypatch):
    api, client = setup
    monkeypatch.setenv("SIGNUP_EMAIL_CONFIRMATION", "false")
    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 201
    assert response.json()["email_confirmation_required"] is False
    assert client.auth.admin.create_user.call_args.args[0]["email_confirm"] is True
    client.auth.resend.assert_not_called()


def test_confirmation_email_failure_keeps_account_without_leaking(setup):
    api, client = setup
    client.auth.resend.side_effect = AuthApiError(f"fictional detail {PAYLOAD['email']}", 500, "unexpected_failure")
    response = api.post("/auth/signup", json=PAYLOAD)
    # The account is complete; the app can ask for a new code.
    assert response.status_code == 201
    assert response.json()["email_confirmation_required"] is True
    client.auth.admin.delete_user.assert_not_called()
    logs = client.captured_logs.getvalue()
    assert "confirmation_email_failed" in logs
    assert PAYLOAD["email"] not in logs


@pytest.mark.parametrize("name,expected", [
    ("  Fictional Traveller  ", "Fictional Traveller"), ("A", "A"),
    ("A" * 60, "A" * 60), ("", None), ("   ", None), (None, None),
])
def test_optional_name(setup, name, expected):
    api, client = setup
    response = api.post("/auth/signup", json={**PAYLOAD, "name": name})
    assert response.status_code == 201
    assert response.json() == {"id": USER_ID, "email": PAYLOAD["email"], "email_confirmation_required": True}
    attributes = client.auth.admin.create_user.call_args.args[0]
    if expected is None:
        assert "user_metadata" not in attributes
    else:
        assert attributes["user_metadata"] == {"display_name": expected}
        assert expected not in response.text + client.captured_logs.getvalue()
    assert "display_name" not in attributes["app_metadata"]
    assert "name" not in attributes["app_metadata"]


@pytest.mark.parametrize("name", ["A" * 61, "  " + "A" * 61 + "  ", 123])
def test_invalid_name_has_generic_error(setup, name):
    api, client = setup
    response = api.post("/auth/signup", json={**PAYLOAD, "name": name})
    assert response.status_code == 422
    assert response.json() == {"detail": ELIGIBILITY_ERROR}
    if isinstance(name, str):
        assert name not in response.text + client.captured_logs.getvalue()
    client.auth.admin.create_user.assert_not_called()


@pytest.mark.parametrize("password,status", [
    ("A1" + "a" * 70, 201), ("A1" + "a" * 71, 422),
    ("A1" + "é" * 35, 201), ("A1" + "é" * 36, 422),
])
def test_password_maximum(setup, password, status):
    api, client = setup
    response = api.post("/auth/signup", json={**PAYLOAD, "password": password, "confirm_password": password})
    assert response.status_code == status
    if status == 422:
        assert response.json() == {"detail": ELIGIBILITY_ERROR}
        client.auth.admin.create_user.assert_not_called()
    else:
        assert client.auth.admin.create_user.call_args.args[0]["password"] == password
    assert password not in response.text + client.captured_logs.getvalue()


@pytest.mark.parametrize("changes", [
    {"confirm_password": "Another123"}, {"password": "short", "confirm_password": "short"},
    {"password": "onlyletters", "confirm_password": "onlyletters"},
    {"password": "12345678", "confirm_password": "12345678"},
    {"nic": "951501234V"}, {"nic": "199515001234"}, {"nic": "199586701234"},
    {"email": "not-an-email"}, {"nic": 955501234}, {"role": "admin"},
    {"user_metadata": {"role": "admin"}},
])
def test_invalid(setup, changes, caplog):
    api, client = setup
    payload = {**PAYLOAD, **changes}
    response = api.post("/auth/signup", json=payload)
    assert response.status_code == 422
    assert response.json() == {"detail": ELIGIBILITY_ERROR}
    assert str(payload["nic"]) not in response.text + caplog.text + client.captured_logs.getvalue()
    client.auth.admin.create_user.assert_not_called()
    client.rpc.assert_called_once()  # Invalid submissions consume a rate-limit attempt.


def test_malformed_body_does_not_echo(setup):
    api, _ = setup
    response = api.post("/auth/signup", content='{"nic":"955501234V",', headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert PAYLOAD["nic"] not in response.text


def test_rate_limit(setup, monkeypatch):
    api, client = setup
    monkeypatch.setenv("SIGNUP_RATE_LIMIT_PER_HOUR", "2")
    client.rpc.return_value.execute.return_value.data = False
    response = api.post("/auth/signup", json=PAYLOAD, headers={"X-Forwarded-For": "192.0.2.1"})
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "3600"
    assert client.rpc.call_args.args[1]["max_attempts"] == 2
    assert "192.0.2.1" not in str(client.rpc.call_args)
    client.auth.admin.create_user.assert_not_called()


def test_profile_failure_deletes_user(setup, caplog):
    api, client = setup
    client.table("profiles").insert.return_value.execute.side_effect = RuntimeError("fictional DB failure")
    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    client.auth.admin.delete_user.assert_called_once_with(USER_ID)
    client.table("nic_registry").delete.return_value.eq.assert_called_once_with("user_id", USER_ID)
    assert PAYLOAD["nic"] not in response.text + caplog.text


def test_compensation_failure_has_only_fixed_log(setup):
    api, client = setup
    client.table("profiles").insert.return_value.execute.side_effect = RuntimeError("fictional insert detail")
    client.auth.admin.delete_user.side_effect = RuntimeError("fictional deletion detail")
    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    logs = client.captured_logs.getvalue()
    assert "signup_compensation_failed" in logs
    assert "fictional deletion detail" not in logs + response.text
    assert PAYLOAD["nic"] not in logs + response.text


def test_duplicate_email(setup):
    api, client = setup
    client.auth.admin.create_user.side_effect = AuthApiError("fictional duplicate", 422, "email_exists")
    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 409
    assert response.json() == {"detail": "email already registered"}


def test_dependency_failure_is_generic(setup):
    api, client = setup
    client.rpc.return_value.execute.side_effect = RuntimeError("fictional upstream detail")
    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    assert "upstream" not in response.text


@pytest.mark.parametrize("branch,reason", [
    ("configuration", "supabase_not_configured"),
    ("initialization", "supabase_client_initialization_failed"),
    ("rate_limit", "rate_limiter_unavailable"),
    ("auth_create", "auth_create_failed"),
    ("registry", "registry_unavailable"),
    ("profile", "profile_unavailable"),
])
def test_failure_logs_only_fixed_server_reason(setup, monkeypatch, branch, reason):
    api, client = setup
    from app.core.db import SupabaseNotConfiguredError

    private_pepper = "fictional-sensitive-pepper-never-use-in-production"
    monkeypatch.setenv("NIC_HASH_PEPPER", private_pepper)
    private_values = [PAYLOAD["nic"], PAYLOAD["password"], PAYLOAD["email"],
                      private_pepper, "fictional-private-key-diagnostic"]
    private_detail = " ".join(private_values)
    if branch in ("configuration", "initialization"):
        api.app.dependency_overrides.pop(admin_client)
        failure = SupabaseNotConfiguredError(private_detail) if branch == "configuration" else AttributeError(private_detail)
        monkeypatch.setattr("app.modules.auth.router.get_admin_client", Mock(side_effect=failure))
    elif branch == "rate_limit":
        client.rpc.return_value.execute.side_effect = RuntimeError(private_detail)
    elif branch == "auth_create":
        client.auth.admin.create_user.side_effect = AuthApiError(private_detail, 503, "unexpected_failure")
    else:
        table = "nic_registry" if branch == "registry" else "profiles"
        client.table(table).insert.return_value.execute.side_effect = RuntimeError(private_detail)

    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    logs = client.captured_logs.getvalue()
    message = f"{reason} class=RuntimeError status=unknown code=unknown" if branch == "rate_limit" else reason
    if branch in ("registry", "profile"):
        target = "nic_registry" if branch == "registry" else "profiles"
        message = f"{reason} class=RuntimeError status=unknown code=unknown target={target}"
    assert f'"message": "{message}"' in logs
    assert reason not in response.text
    assert "Traceback" not in logs
    for value in private_values:
        assert value not in logs + response.text


def test_duplicate_email_does_not_log_service_failure(setup):
    api, client = setup
    client.auth.admin.create_user.side_effect = AuthApiError("fictional duplicate", 422, "email_exists")
    assert api.post("/auth/signup", json=PAYLOAD).status_code == 409
    assert "auth_create_failed" not in client.captured_logs.getvalue()


@pytest.mark.parametrize("table,reason", [("nic_registry", "registry_unavailable"), ("profiles", "profile_unavailable")])
def test_table_permission_failure_is_diagnosable_and_rolls_back(setup, table, reason):
    api, client = setup
    client.table(table).insert.return_value.execute.side_effect = APIError({
        "code": "42501", "message": PAYLOAD["nic"],
        "details": PAYLOAD["password"], "hint": "fictional-private-key",
    })
    response = api.post("/auth/signup", json=PAYLOAD)
    assert response.status_code == 503
    assert response.json() == {"detail": "Signup temporarily unavailable"}
    client.auth.admin.delete_user.assert_called_once_with(USER_ID)
    logs = client.captured_logs.getvalue()
    assert f"{reason} class=APIError status=unknown code=42501 target={table}" in logs
    for private in [PAYLOAD["nic"], PAYLOAD["password"], "fictional-private-key"]:
        assert private not in logs + response.text


def test_me_country_from_profile(setup, monkeypatch):
    api, client = setup
    monkeypatch.setenv("APP_ENV", "dev")
    response = api.get("/auth/me", headers={"X-Dev-Role": "traveller"})
    assert response.status_code == 200
    assert response.json()["country"] == "LK"
    assert set(response.json()) == {"id", "email", "role", "country"}


def attach_registry_backend(client):
    """Mock Supabase with an atomic primary key, cascade deletes and failure hooks.

    This simulates the DB contract; it is not a substitute for applying the SQL.
    """
    state = SimpleNamespace(users={}, rows=[], profiles={}, lock=Lock(), barrier=None,
                            sequence=10, failure=None, registry_after_commit=False)

    def create_user(attrs):
        with state.lock:
            state.sequence += 1
            user = SimpleNamespace(id=str(UUID(int=state.sequence)), email=attrs["email"])
            state.users[user.id] = user
            return SimpleNamespace(user=user)

    def delete_user(user_id):
        with state.lock:
            state.users.pop(user_id, None)
            state.profiles.pop(user_id, None)
            state.rows[:] = [row for row in state.rows if row["user_id"] != user_id]

    def insert(name, values):
        if name == "nic_registry" and state.barrier:
            state.barrier.wait(timeout=10)
        with state.lock:
            if name == "nic_registry":
                if any(hmac.compare_digest(row["nic_hash"], values["nic_hash"]) for row in state.rows):
                    raise APIError({"code": "23505", "message": "fictional unique constraint", "details": "private detail"})
                if state.failure == name and not state.registry_after_commit:
                    raise RuntimeError("fictional registry failure")
                state.rows.append(values)
                if state.failure == name:
                    raise RuntimeError("fictional lost insert response")
            elif name == "profiles":
                if state.failure == name:
                    raise RuntimeError("fictional profile failure")
                state.profiles[values["id"]] = values
        return SimpleNamespace(data=[values])

    def delete_registry(user_id):
        with state.lock:
            state.rows[:] = [row for row in state.rows if row["user_id"] != user_id]

    def table(name):
        query = Mock()
        query.insert.side_effect = lambda values: SimpleNamespace(execute=lambda: insert(name, values))
        query.delete.return_value.eq.side_effect = lambda field, value: SimpleNamespace(execute=lambda: delete_registry(value))
        return query

    client.auth.admin.create_user.side_effect = create_user
    client.auth.admin.delete_user.side_effect = delete_user
    client.table.side_effect = table
    return state


@pytest.mark.parametrize("second_nic", ["955501234V", "199555001234"])
def test_duplicate_nic_leaves_only_original_account(setup, second_nic):
    api, client = setup
    state = attach_registry_backend(client)
    assert api.post("/auth/signup", json=PAYLOAD).status_code == 201
    response = api.post("/auth/signup", json={**PAYLOAD, "email": "second@example.com", "nic": second_nic})
    assert response.status_code == 409
    assert response.json() == {"detail": ACCOUNT_CONFLICT}
    assert len(state.users) == len(state.rows) == len(state.profiles) == 1
    assert state.rows[0]["user_id"] in state.users
    assert "registered" not in response.text and "NIC" not in response.text


def test_concurrent_old_new_signups_only_one_survives(setup):
    api, client = setup
    state = attach_registry_backend(client)
    # Both users must exist before either registry insertion can win.
    state.barrier = Barrier(2)
    inputs = [PAYLOAD, {**PAYLOAD, "email": "second@example.com", "nic": "199555001234"}]
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda payload: api.post("/auth/signup", json=payload), inputs))
    assert sorted(response.status_code for response in responses) == [201, 409]
    assert len(state.users) == len(state.rows) == len(state.profiles) == 1
    winner = next(response.json()["id"] for response in responses if response.status_code == 201)
    assert state.rows[0]["user_id"] == winner
    assert winner in state.users and winner in state.profiles


@pytest.mark.parametrize("failure,after_commit", [("nic_registry", False), ("nic_registry", True), ("profiles", False)])
def test_failed_signup_cleans_all_rows(setup, failure, after_commit):
    api, client = setup
    state = attach_registry_backend(client)
    state.failure, state.registry_after_commit = failure, after_commit
    assert api.post("/auth/signup", json=PAYLOAD).status_code == 503
    assert not state.users and not state.rows and not state.profiles


@pytest.mark.parametrize("table", ["nic_registry", "profiles"])
def test_private_upstream_exception_is_not_chained_or_logged(setup, table):
    _, client = setup
    # Defensive test: even a misbehaving upstream error must not be reflected.
    client.table(table).insert.return_value.execute.side_effect = APIError({
        "code": "23505" if table == "nic_registry" else "XX000",
        "message": PAYLOAD["nic"], "details": "199555001234",
    })
    data = SignupRequest(**PAYLOAD)
    with pytest.raises(HTTPException) as caught:
        signup(data, client)
    assert caught.value.__context__ is None and caught.value.__cause__ is None
    public = repr(caught.value) + str(caught.value) + client.captured_logs.getvalue()
    assert PAYLOAD["nic"] not in public and "199555001234" not in public
    assert data.nic.get_secret_value() == ""


def test_cleanup_retries_transient_failures(setup):
    api, client = setup
    client.table("profiles").insert.return_value.execute.side_effect = RuntimeError("fictional insert failure")
    client.table("nic_registry").delete.return_value.eq.return_value.execute.side_effect = [RuntimeError("fictional transient"), None]
    client.auth.admin.delete_user.side_effect = [RuntimeError("fictional transient"), None]
    assert api.post("/auth/signup", json=PAYLOAD).status_code == 503
    assert client.auth.admin.delete_user.call_count == 2
    assert client.table("nic_registry").delete.return_value.eq.return_value.execute.call_count == 2


def test_startup_requires_pepper_in_non_test_environments(monkeypatch):
    from app.core.config import Settings

    for environment in ("dev", "production", "staging"):
        for value in (None, "short-fictional-pepper"):
            settings = Settings(_env_file=None, app_env=environment, nic_hash_pepper=value)
            monkeypatch.setattr("main.get_settings", lambda: settings)
            with pytest.raises(RuntimeError, match="NIC_HASH_PEPPER must be configured"):
                with TestClient(create_app()):
                    pass


def test_test_environment_may_start_without_pepper(monkeypatch):
    from app.core.config import Settings

    monkeypatch.setattr("main.get_settings", lambda: Settings(_env_file=None, app_env="test", nic_hash_pepper=None))
    with TestClient(create_app()) as api:
        assert api.get("/health").status_code == 200


def test_registry_is_private_to_auth():
    import ast
    from pathlib import Path

    app = Path(__file__).resolve().parents[1] / "app"
    for path in app.rglob("*.py"):
        if path.is_relative_to(app / "modules" / "auth"):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                assert "nic_registry" not in node.value, str(path)
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
                assert module != "app.modules.auth" and not module.startswith("app.modules.auth."), str(path)
            if isinstance(node, ast.Import):
                assert not any(alias.name == "app.modules.auth" or alias.name.startswith("app.modules.auth.") for alias in node.names), str(path)


def test_registry_has_no_api_surface(setup):
    api, _ = setup
    schema = api.get("/openapi.json").json()
    assert "nic_registry" not in str(schema)
    assert "nic_hash" not in str(schema)
    assert api.get("/auth/nic_registry").status_code == 404
