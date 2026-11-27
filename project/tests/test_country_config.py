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
    assert country.reporting.timezones == ["Asia/Colombo"]
    assert country.permits_reporting_scope("western")
    assert country.district_region("colombo") == "western"
    assert country.publishes_consent_notice("v1", "en")
    assert country.reporting.consent_notices["v1"]["si"].text_needs_native_review
    assert country.reporting.consent_notices["v1"]["ta"].text_needs_native_review


def test_v1_consent_notices_expose_complete_localized_copy() -> None:
    notices = get_country("lk").reporting.consent_notices["v1"]
    required = {"title", "intro", "option_anonymous_label", "option_anonymous_text",
                "option_share_label", "option_share_text", "footer"}
    assert set(notices) == {"en", "si", "ta"}
    for notice in notices.values():
        serialized = notice.model_dump()
        assert required <= set(serialized)
        assert all(serialized[field] for field in required)
    assert not notices["en"].text_needs_native_review
    assert notices["si"].text_needs_native_review and notices["ta"].text_needs_native_review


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
    record["reporting"]["district_regions"].pop("colombo")
    with pytest.raises(ValidationError):
        CountryRecord.model_validate(record)
    record = get_country("lk").model_dump()
    record["reporting"]["consent_notices"]["v1"].pop("ta")
    with pytest.raises(ValidationError):
        CountryRecord.model_validate(record)
    record = get_country("lk").model_dump()
    record["reporting"]["timezones"] = ["not a timezone"]
    with pytest.raises(ValidationError):
        CountryRecord.model_validate(record)
    record = get_country("lk").model_dump()
    record["reporting"]["district_regions"]["colombo"] = "not-configured"
    with pytest.raises(ValidationError):
        CountryRecord.model_validate(record)


def test_every_lk_district_has_one_reviewable_administrative_region() -> None:
    country = get_country("lk")
    assert set(country.reporting.district_regions) == set(country.districts)
    assert set(country.reporting.district_regions.values()) <= set(country.reporting.regions)
    assert country.reporting.district_region_mapping_needs_review is True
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
