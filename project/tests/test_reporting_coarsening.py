"""Synthetic geometry only. Fixed failure messages never echo input values."""

import logging
import math
import traceback

import pytest

from app.core.countries import CountryRecord
from app.modules.reports.service import coarsen, get_district_centre


def _check(condition: bool) -> None:
    if not condition:
        raise AssertionError("coarsening_expectation_failed")


def _country() -> CountryRecord:
    return CountryRecord.model_validate({
        "code": "zz", "name": "Fictional Country", "default_language": "en",
        "enabled_languages": ["en"], "emergency_numbers": {},
        "map_region": {"bounding_box": {"south": -1, "west": -1, "north": 1, "east": 1},
                       "default_centre": {"lat": 0, "lng": 0}, "default_zoom": 1},
        "routing_region": "zz", "enabled_travel_modes": ["walk"],
        "districts": {"fixture": {"centre": {"lat": 1 / 8, "lng": 1 / 16}}},
    })


def _distance(a, b):
    lat1, lat2 = map(math.radians, (a[0], b[0]))
    dlat = lat2 - lat1
    dlng = math.radians(b[1] - a[1])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * 6_371_008.8 * math.asin(math.sqrt(min(1, h)))


def test_nearby_same_cell_far_apart_not_same_cell():
    centre = coarsen(1 / 8, 1 / 16)
    for offset in (-1 / 10000, 0, 1 / 10000):
        _check(coarsen(centre[0] + offset, centre[1] + offset) == centre)
    _check(coarsen(1 / 8, 1 / 16) != coarsen(5 + 1 / 8, 5 + 1 / 16))


@pytest.mark.parametrize("case_index", range(9))
def test_deterministic_idempotent_finite_rounded_and_no_passthrough(case_index):
    points = [(1 / 8, 1 / 16), (-1 / 8, -1 / 16), (0, 0),
              (45 + 1 / 8, 120 + 1 / 16), (-45 - 1 / 8, -120 - 1 / 16),
              (80 + 1 / 8, 30 + 1 / 16), (-80 - 1 / 8, -30 - 1 / 16),
              (90 - 1 / 10000, 170 + 1 / 16), (-90 + 1 / 10000, -170 - 1 / 16)]
    point = points[case_index]
    result = coarsen(*point)
    _check(result == coarsen(*point) and result == coarsen(*result))
    _check(result != point)
    _check(isinstance(result, tuple) and len(result) == 2)
    _check(all(type(value) is float and math.isfinite(value) and round(value, 4) == value for value in result))
    _check(-90 < result[0] < 90 and -180 <= result[1] < 180)
    _check(_distance(point, result) < 1500)


def test_nominal_one_kilometre_spacing_in_both_axes():
    # At equator and high latitudes, row-centre longitude bands stay nominally
    # 1 km wide; this is not the shrinking-width fixed-decimal-degree grid.
    for latitude in (0, 40, -40, 80, -80):
        centre = coarsen(latitude, 1 / 8)
        east = coarsen(centre[0], centre[1] + 0.009 / math.cos(math.radians(centre[0])))
        north = coarsen(centre[0] + 0.009, centre[1])
        north_aligned = (north[0], centre[1])
        _check(980 < _distance(centre, east) < 1020)
        _check(980 < _distance(centre, north_aligned) < 1020)


def test_edges_and_poles_have_deterministic_conventions():
    _check(coarsen(0, -180) == coarsen(0, 180))
    for pole in (-90, 90):
        _check(coarsen(pole, -180) == coarsen(pole, 0) == coarsen(pole, 180))
    # The equator is a fixed row edge: arbitrarily close points can differ.
    _check(coarsen(-1 / 1000000, 0) != coarsen(1 / 1000000, 0))


def test_invalid_coordinates_raise_only_fixed_error_without_validation_input(caplog, capsys):
    class UnsupportedNumber:
        def __repr__(self):
            raise AssertionError("numeric_repr_must_not_be_used")

        def __float__(self):
            raise AssertionError("numeric_conversion_must_not_be_used")

    invalid = [(90 + 1 / 8, 1 / 16), (-90 - 1 / 8, 1 / 16),
               (1 / 8, 180 + 1 / 16), (1 / 8, -180 - 1 / 16),
               (float("nan"), 0), (0, float("inf")), (float("-inf"), 0),
               (True, 0), (0, False), ("fixture", 0), (0, None),
               (10 ** 1000, 0), (UnsupportedNumber(), 0)]
    with caplog.at_level(logging.DEBUG):
        for pair in invalid:
            try:
                coarsen(*pair)
            except ValueError as error:
                _check(error.args == ("invalid_coordinates",))
                _check(not hasattr(error, "errors") and error.__cause__ is None)
                rendered = "".join(traceback.format_exception(error))
                for value in pair:
                    if type(value) is float and math.isfinite(value) and value != 0:
                        _check(str(value) not in rendered and str(value) not in repr(error))
            else:
                raise AssertionError("invalid_coordinates_were_accepted")
    captured = capsys.readouterr()
    _check(not caplog.records and not captured.out and not captured.err)


def test_district_centre_from_loaded_config_without_io_or_mutation():
    country = _country()
    before = country.model_dump_json()
    result = get_district_centre(country, "fixture")
    centre = country.districts["fixture"].centre
    _check(result == (centre.lat, centre.lng))
    _check(before == country.model_dump_json())
    _check(all(round(value, 4) == value for value in result))


def test_missing_district_is_not_country_map_centre_or_location_fallback(caplog):
    country = _country()
    country.districts.clear()
    for key in ("fixture", "missing-fixture", "", None, "x" * 65):
        try:
            get_district_centre(country, key)
        except ValueError as error:
            _check(error.args == ("district_not_configured",))
        else:
            raise AssertionError("missing_district_was_accepted")
    _check(not caplog.records)


def test_country_districts_are_optional_and_untrusted_extra_fields_rejected():
    from pydantic import ValidationError

    payload = _country().model_dump()
    payload.pop("districts")
    _check(CountryRecord.model_validate(payload).districts == {})
    payload["districts"] = {"fixture": {"centre": {"lat": 0, "lng": 0}, "unexpected": True}}
    try:
        CountryRecord.model_validate(payload)
    except ValidationError:
        pass
    else:
        raise AssertionError("invalid_district_schema_was_accepted")


def test_corrupted_public_district_centre_uses_fixed_error():
    country = _country()
    centre = country.districts["fixture"].centre
    object.__setattr__(centre, "lat", float("nan"))
    try:
        get_district_centre(country, "fixture")
    except ValueError as error:
        _check(error.args == ("invalid_district_configuration",))
    else:
        raise AssertionError("corrupted_district_was_accepted")
