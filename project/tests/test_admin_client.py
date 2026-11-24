"""Admin SDK construction uses fictional configuration and never makes requests."""

from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.core.db import SupabaseNotConfiguredError, get_admin_client


def test_admin_client_constructs_with_sync_storage_and_no_session(monkeypatch):
    monkeypatch.setattr("app.core.config.get_settings", lambda: SimpleNamespace(
        supabase_url="https://project.example.invalid",
        supabase_secret_key=SecretStr("fictional-admin-credential"),
    ))

    def no_network(*args, **kwargs):
        pytest.fail("Admin client construction must not make network requests")

    monkeypatch.setattr(httpx.Client, "send", no_network)
    client = get_admin_client()
    assert client.auth.admin is not None
    assert client.options.auto_refresh_token is False
    assert client.options.persist_session is False
    assert client.options.storage is not None


@pytest.mark.parametrize("missing", ["supabase_url", "supabase_secret_key"])
def test_missing_admin_configuration_has_typed_safe_failure(monkeypatch, missing):
    configuration = {
        "supabase_url": "https://project.example.invalid",
        "supabase_secret_key": SecretStr("fictional-admin-credential"),
    }
    configuration[missing] = None
    monkeypatch.setattr("app.core.config.get_settings", lambda: SimpleNamespace(**configuration))
    with pytest.raises(SupabaseNotConfiguredError, match="^Supabase admin configuration is missing$"):
        get_admin_client()
