"""Presence checks do not interpret narratives or judge report quality."""

import pytest
from pydantic import ValidationError

from app.agents.integrity.missing_information import (
    MissingInformationResult, ReportInformation, check_missing_information,
)


def test_confirmed_missing_fields_are_flagged_without_returning_the_narrative():
    result = check_missing_information("Someone followed me.", ReportInformation(
        incident_time_provided=False, approximate_location_provided=False))
    assert result.status == "checked"
    assert result.missing_fields == ("incident_time", "approximate_location")
    assert result.needs_more_information
    assert not result.unassessed_fields
    assert "Someone" not in result.model_dump_json()


def test_unknown_metadata_is_unassessed_not_missing():
    result = check_missing_information("Someone followed me yesterday at the station.")
    assert result.status == "partial"
    assert not result.missing_fields
    assert result.unassessed_fields == ("incident_time", "approximate_location")


@pytest.mark.parametrize("text", ["", "   ", "!!!", "123456", "[PHONE_1] [PERSON_1]",
                                  "https://example.invalid/private www.example.invalid"])
def test_missing_description_including_only_placeholders_or_links(text):
    result = check_missing_information(text, ReportInformation(
        incident_time_provided=True, approximate_location_provided=True))
    assert result.status == "checked"
    assert result.missing_fields == ("incident_description",)


@pytest.mark.parametrize("text", ["Help!", "උදව් කරන්න", "உதவி", "Someone මට followed"])
def test_short_and_multilingual_descriptions_count_as_present(text):
    result = check_missing_information(text, ReportInformation(
        incident_time_provided=True, approximate_location_provided=True))
    assert result.status == "checked"
    assert not result.needs_more_information
    assert result.assessment_scope == "presence_only"


@pytest.mark.parametrize("text", [None, 123, "x" * 10001])
def test_invalid_text_never_produces_a_clean_check(text):
    assert check_missing_information(text).status == "unavailable"


@pytest.mark.parametrize("value", ["false", 0, 1])
def test_presence_flags_require_actual_booleans(value):
    with pytest.raises(ValidationError):
        ReportInformation(incident_time_provided=value)


def test_corrupt_injected_metadata_is_sanitized():
    information = ReportInformation.model_construct(incident_time_provided="private-value")
    result = check_missing_information("An incident.", information)
    assert result.status == "unavailable"
    assert "private-value" not in result.model_dump_json()


def test_result_cannot_claim_unassessed_fields_are_confirmed_missing():
    with pytest.raises(ValidationError):
        MissingInformationResult(status="partial", missing_fields=("incident_time",))
