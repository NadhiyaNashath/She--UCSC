"""Fictional identifiers only; outputs contain counts, never detected values."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.agents.integrity import identifying_details as tool
from app.agents.integrity.identifying_details import (
    IdentifierFinding, IdentifyingDetailResult, check_identifying_details,
)


def summaries(text):
    return {item.category: item.count for item in check_identifying_details(text).findings}


@pytest.mark.parametrize("phone", [
    "077" + "0" * 7, "+9477" + "0" * 7, "009477" + "0" * 7,
    "(077) 000-0000", "+94 (0)77 000 0000",
    "zero seven seven triple zero double zero double zero",
    "plus nine four seven seven triple zero double zero double zero",
])
def test_unmasked_sri_lankan_phone_formats_are_flagged(phone):
    result = check_identifying_details("Contact " + phone)
    assert result.possible_identifying_details and result.patterns_checked
    assert summaries("Contact " + phone) == {"phone_number": 1}
    assert phone not in result.model_dump_json()


@pytest.mark.parametrize("identifier", [
    "955501234V", "955501234v", "955 501 234 X", "199555001234", "1995 5500 1234",
])
def test_nic_shaped_values_are_review_signals_not_identity_verification(identifier):
    result = check_identifying_details("Reference " + identifier)
    assert result.status == "partial"
    assert summaries("Reference " + identifier) == {"nic_like_number": 1}
    assert identifier not in result.model_dump_json()


def test_email_occurrences_and_repeated_values_are_counted_without_exposing_them():
    text = "Contact person@example.invalid or person@example.invalid."
    result = check_identifying_details(text)
    assert summaries(text) == {"email_address": 2}
    assert "person@example.invalid" not in result.model_dump_json()
    assert "person@example.invalid" not in repr(result)


def test_mixed_identifiers_return_only_fixed_categories_and_counts():
    text = "Call 0770000000, email person@example.invalid, reference 955501234V."
    result = check_identifying_details(text)
    assert summaries(text) == {"phone_number": 1, "email_address": 1, "nic_like_number": 1}
    assert set(result.model_dump()) == {"status", "patterns_checked", "findings", "unassessed_categories"}
    assert all(set(item.model_dump()) == {"category", "count"} for item in result.findings)
    for value in ("0770000000", "person@example.invalid", "955501234V"):
        assert value not in repr(result) and value not in result.model_dump_json()


@pytest.mark.parametrize("start", [0x0DE6, 0x0BE6])
def test_sinhala_and_tamil_numerals_are_recognized(start):
    phone = "0770000000"
    localized = "".join(chr(start + int(digit)) for digit in phone)
    assert summaries("Contact " + localized) == {"phone_number": 1}


@pytest.mark.parametrize("text", [
    "Contact [PHONE_1], [EMAIL_1], [ID_1] or [PERSON_1].",
    "[PHONE_1] [PHONE_1] [EMAIL_2] [ID_10]",
    "A fictional incident at a fictional bus stop.",
    "At 17:30 on 2026-11-27 there were 12 people waiting.",
    "The bus number was 120 and the fare was 200 rupees.",
    "බස් නැවතුම අසල සිදුවීමක් වාර්තා කළා.",
    "பேருந்து நிறுத்தம் அருகில் ஒரு சம்பவம் நடந்தது.",
])
def test_placeholders_times_dates_and_normal_text_are_not_identifiers(text):
    result = check_identifying_details(text)
    assert not result.possible_identifying_details and result.patterns_checked
    assert result.status == "partial"


def test_no_pattern_matches_is_never_complete_privacy_clearance():
    result = check_identifying_details("My name is Fictional Person and I live at Fictional Road.")
    assert not result.possible_identifying_details
    assert result.status == "partial"
    assert result.unassessed_categories == ("person_name", "street_address", "other_identifiers")


@pytest.mark.parametrize("text", ["", " \n\t "])
def test_blank_input_does_not_claim_checks_completed(text):
    result = check_identifying_details(text)
    assert result.status == "insufficient_text" and not result.patterns_checked


@pytest.mark.parametrize("text", [None, 123, b"not a string", "x" * 10001])
def test_invalid_or_overlong_input_is_unavailable(text):
    result = check_identifying_details(text)
    assert result.status == "unavailable" and not result.patterns_checked


def test_detector_failure_does_not_log_or_return_input_or_exception(monkeypatch, caplog):
    private = "fictional-private-provider-diagnostic"
    detector = Mock(side_effect=RuntimeError(private))
    monkeypatch.setattr(tool, "redact", detector)
    result = check_identifying_details("Contact person@example.invalid")
    assert result.status == "unavailable" and not result.patterns_checked
    assert private not in result.model_dump_json() and private not in caplog.text
    assert "person@example.invalid" not in caplog.text


@pytest.mark.parametrize("replacement", [
    SimpleNamespace(type="UNKNOWN", count=1), SimpleNamespace(type="PHONE", count=True),
    SimpleNamespace(type="PHONE", count=0), SimpleNamespace(type="EMAIL", count=10001),
])
def test_unexpected_detector_summaries_fail_closed(monkeypatch, replacement):
    monkeypatch.setattr(tool, "redact", lambda text: SimpleNamespace(replacements=[replacement]))
    assert check_identifying_details("Fictional report").status == "unavailable"


def test_output_schema_rejects_actual_values_and_inconsistent_status():
    with pytest.raises(ValidationError):
        IdentifierFinding(category="email_address", count=1, value="person@example.invalid")
    with pytest.raises(ValidationError):
        IdentifyingDetailResult(status="partial", patterns_checked=False)
    with pytest.raises(ValidationError):
        IdentifyingDetailResult(status="unavailable", patterns_checked=True)
