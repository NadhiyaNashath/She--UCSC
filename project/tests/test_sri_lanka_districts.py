"""Public config parity/bounds checks, not report or personal-location fixtures."""

import json
from pathlib import Path
import re

from app.core.countries import CountryRecord
from app.modules.reports.service import get_district_centre

ROOT = Path(__file__).resolve().parents[2]


def _config():
    return CountryRecord.model_validate_json((ROOT / "project/app/shared/countries/lk.json").read_text(encoding="utf-8"))


def _check(condition):
    if not condition:
        raise AssertionError("public_district_configuration_check_failed")


def test_all_frontend_district_ids_exist_exactly_once_in_country_config():
    source = (ROOT / "frontend/src/features/reporting/districts.ts").read_text(encoding="utf-8")
    ids = re.findall(r"\bid:\s*'([^']+)'", source)
    _check(len(ids) == len(set(ids)) == 25)
    _check(set(_config().districts) == set(ids))


def test_all_public_district_centres_are_inside_configured_country_bounds():
    country = _config()
    bounds = country.map_region.bounding_box
    for key, district in country.districts.items():
        centre = district.centre
        _check(bounds.south <= centre.lat <= bounds.north)
        _check(bounds.west <= centre.lng <= bounds.east)
        _check(get_district_centre(country, key) == (centre.lat, centre.lng))
        _check(round(centre.lat, 4) == centre.lat and round(centre.lng, 4) == centre.lng)


def test_names_match_existing_frontend_labels_and_native_review_is_explicit():
    labels = {
        language: json.loads((ROOT / f"frontend/src/i18n/locales/{language}/reporting.json").read_text(encoding="utf-8"))["districts"]
        for language in ("en", "si", "ta")
    }
    for key, district in _config().districts.items():
        _check(set(district.names) == {"en", "si", "ta"})
        _check(all(district.names[language] == labels[language][key] for language in labels))
        _check(district.names_need_native_review is True)


def test_no_duplicate_district_json_keys():
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise AssertionError("duplicate_configuration_key")
            result[key] = value
        return result

    json.loads((ROOT / "project/app/shared/countries/lk.json").read_text(encoding="utf-8"), object_pairs_hook=unique_object)
