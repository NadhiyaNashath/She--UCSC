"""Owner D: country/config validation and JSON-only country extension."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.core.config import Settings
from app.core.countries import CountryRecord, get_country, load_countries
from main import create_app


def test_sri_lanka_configuration() -> None:
    country = get_country("LK")
    assert country.code == "lk"
    assert country.default_language in country.enabled_languages
    assert set(country.enabled_languages) == {"si", "ta", "en"}
    assert country.emergency_numbers["police"] == "119"
    assert country.enabled_travel_modes == ["walk", "drive"]
    assert country.map_region.bounding_box.south < country.map_region.default_centre.lat < country.map_region.bounding_box.north


@pytest.mark.parametrize("code", ["zz", "../lk", "", "lkk"])
def test_unknown_or_invalid_country(code: str) -> None:
    with pytest.raises(KeyError):
        get_country(code)
    with TestClient(create_app()) as client:
        if "/" not in code and code:
            assert client.get(f"/config/country/{code}").status_code == 404


def test_new_country_requires_only_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    record = get_country("lk").model_dump()
    record.update(code="zz", name="Fictional Country", emergency_numbers={})
    (tmp_path / "zz.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setenv("COUNTRIES_DIR", str(tmp_path))
    assert set(load_countries()) == {"zz"}
    assert get_country("ZZ").name == "Fictional Country"
    with TestClient(create_app()) as client:
        assert client.get("/config/country/zz").json()["code"] == "zz"


def test_country_invariants() -> None:
    record = get_country("lk").model_dump()
    record["default_language"] = "zz"
    with pytest.raises(ValidationError):
        CountryRecord.model_validate(record)
    record = get_country("lk").model_dump()
    record["map_region"]["bounding_box"]["south"] = 30
    with pytest.raises(ValidationError):
        CountryRecord.model_validate(record)


def test_environment_settings_without_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("CORS_ORIGINS", '["http://localhost:3000"]')
    settings = Settings(_env_file=None)
    assert settings.app_env == "staging"
    assert settings.cors_origins == ["http://localhost:3000"]


def test_comma_separated_cors_origins(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", " http://localhost:3000, https://mobile.example.com , ")
    assert Settings(_env_file=None).cors_origins == ["http://localhost:3000", "https://mobile.example.com"]
    with TestClient(create_app()) as client:
        for origin in ("http://localhost:3000", "https://mobile.example.com"):
            response = client.options("/auth/signup", headers={
                "Origin": origin, "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "Authorization, Content-Type",
            })
            assert response.status_code == 200
            assert response.headers["access-control-allow-origin"] == origin
            assert "access-control-allow-credentials" not in response.headers
        response = client.options("/auth/signup", headers={
            "Origin": "https://unlisted.example.com", "Access-Control-Request-Method": "POST",
        })
        assert response.status_code == 400
        assert "access-control-allow-origin" not in response.headers


def test_cors_wildcard_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000,*")
    with pytest.raises(ValidationError, match="explicit origins"):
        Settings(_env_file=None)
