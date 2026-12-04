"""A run without the outside services' keys starts and says plainly what is missing."""

import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from main import create_app

EMPTY = {"supabase_url": None, "supabase_secret_key": None, "groq_api_key": None}


def test_each_missing_service_is_named_with_what_stops_working() -> None:
    supabase, groq = Settings(_env_file=None, **EMPTY).missing_service_keys()
    assert supabase.startswith("SUPABASE_URL and SUPABASE_SECRET_KEY not set:") and "503" in supabase
    assert groq.startswith("GROQ_API_KEY not set:")


def test_only_the_missing_name_is_given_and_never_a_value() -> None:
    settings = Settings(_env_file=None, supabase_url="https://example.invalid", supabase_secret_key=None,
                        groq_api_key="fictional-secret")
    (only,) = settings.missing_service_keys()
    assert only.startswith("SUPABASE_SECRET_KEY not set:")
    assert "fictional-secret" not in only and "example.invalid" not in only


@pytest.mark.parametrize("environment,warned", [("dev", True), ("test", False)])
def test_startup_warns_outside_tests(monkeypatch, caplog, environment: str, warned: bool) -> None:
    monkeypatch.setenv("APP_ENV", environment)
    monkeypatch.setenv("REPORT_PURGE_ENABLED", "false")
    monkeypatch.setenv("REPORT_INTEGRITY_ENABLED", "false")
    monkeypatch.setattr(Settings, "missing_service_keys", lambda self: ["GROQ_API_KEY not set: x"])
    app = create_app()
    monkeypatch.setattr(logging.getLogger("safestep"), "propagate", True)
    with TestClient(app):
        pass
    assert any("GROQ_API_KEY not set" in r.getMessage() for r in caplog.records) is warned
