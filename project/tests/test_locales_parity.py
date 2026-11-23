"""Owner D: locale key parity, placeholders, and configurable fallback."""

import json
from pathlib import Path
from string import Formatter

import pytest

from app.core.config import get_settings
from app.core.countries import load_countries
from app.core.i18n import load_locale, t


def test_all_locale_keys_match() -> None:
    paths = sorted(get_settings().locales_dir.glob("*.json"))
    assert {path.stem for path in paths} >= {"en", "si", "ta"}
    expected = set(load_locale("en"))
    assert expected >= {"app_name", "sos", "route_advice_template", "lowest_reported_exposure", "not_enough_data"}
    for path in paths:
        locale = load_locale(path.stem)
        assert set(locale) == expected, f"Locale key mismatch: {path.name}"
        assert all(value.strip() for value in locale.values())
        # TODO_TRANSLATE is explicitly allowed; parity concerns keys, not translation status.


def test_template_parameters_match_and_placeholders_are_allowed() -> None:
    formatter = Formatter()
    for lang in ("en", "si", "ta"):
        parameters = {name for _, name, _, _ in formatter.parse(t("route_advice_template", lang)) if name}
        assert parameters == {"route_id"}
    assert "TODO_TRANSLATE" in t("sos", "si")
    assert "TODO_TRANSLATE" in t("sos", "ta")


def test_country_languages_have_locales() -> None:
    for country in load_countries().values():
        for lang in country.enabled_languages:
            assert load_locale(lang), (country.code, lang)


def test_unknown_locale_and_missing_key_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "en.json").write_text(json.dumps({"sos": "STUB English"}), encoding="utf-8")
    (tmp_path / "zz.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("LOCALES_DIR", str(tmp_path))
    monkeypatch.setenv("DEFAULT_LANGUAGE", "en")
    assert t("sos", "zz") == "STUB English"
    assert t("sos", "../en") == "STUB English"
    assert t("absent", "zz") == "absent"
    monkeypatch.setenv("DEFAULT_LANGUAGE", "zz")
    assert t("sos") == "sos"


def test_invalid_locale_shape_is_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "zz.json").write_text('{"sos": 1}', encoding="utf-8")
    monkeypatch.setenv("LOCALES_DIR", str(tmp_path))
    with pytest.raises(ValueError):
        load_locale("zz")
