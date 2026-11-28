"""Fictional identifiers only; unverified cleaned text must not be returned."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import ValidationError

from app.agents.integrity import redaction as tool
from app.agents.integrity.identifying_details import IdentifyingDetailResult
from app.agents.integrity.redaction import RedactionRecheckResult, redact_and_recheck
from app.modules.reports.service import RedactionResult


def test_mixed_identifiers_are_replaced_and_the_copy_is_rechecked():
    text = "Call 0770000000, email person@example.invalid, reference 955501234V."
    result = redact_and_recheck(text)
    assert result.status == "partial" and result.supported_patterns_clear and result.changed
    assert result.cleaned_text == "Call [PHONE_1], email [EMAIL_1], reference [ID_1]."
    assert {item.category: item.count for item in result.replacements} == {
        "phone_number": 1, "email_address": 1, "nic_like_number": 1}
    assert result.recheck.patterns_checked and not result.recheck.possible_identifying_details
    assert not result.privacy_cleared and result.persistence == "in_memory_only"
    for value in ("0770000000", "person@example.invalid", "955501234V"):
        assert value not in result.model_dump_json()


def test_repeated_identifier_uses_same_placeholder_and_counts_occurrences():
    result = redact_and_recheck("person@example.invalid and person@example.invalid")
    assert result.cleaned_text == "[EMAIL_1] and [EMAIL_1]"
    assert result.replacements[0].count == 2


def test_existing_placeholders_are_preserved_and_new_labels_do_not_collide():
    result = redact_and_recheck("[PHONE_3] then 0770000000 and [PERSON_1]")
    assert result.cleaned_text == "[PHONE_3] then [PHONE_4] and [PERSON_1]"
    second = redact_and_recheck(result.cleaned_text)
    assert second.cleaned_text == result.cleaned_text
    assert not second.changed and not second.replacements


@pytest.mark.parametrize("text", [
    "A fictional incident near a fictional station.",
    "උදව් කරන්න. ஒரு சம்பவம்.", "[PHONE_1] [EMAIL_1] [PERSON_1]",
    "At 17:30 there were 12 people near bus 120.",
])
def test_other_text_is_preserved(text):
    result = redact_and_recheck(text)
    assert result.status == "partial" and result.cleaned_text == text
    assert not result.changed and not result.replacements


@pytest.mark.parametrize("phone", [
    "+94770000000", "(077) 000-0000",
    "zero seven seven triple zero double zero double zero",
])
def test_existing_supported_phone_formats_are_cleaned(phone):
    result = redact_and_recheck("Contact " + phone)
    assert result.cleaned_text == "Contact [PHONE_1]"
    assert result.supported_patterns_clear


@pytest.mark.parametrize("start", [0x0DE6, 0x0BE6])
def test_localized_numerals_are_cleaned_without_changing_surrounding_text(start):
    phone = "".join(chr(start + int(digit)) for digit in "0770000000")
    assert redact_and_recheck("Contact " + phone).cleaned_text == "Contact [PHONE_1]"


def test_names_and_addresses_remain_unassessed_and_cleaned_narrative_is_hidden_in_repr():
    text = "Fictional Person lives at Fictional Road. Contact 0770000000."
    result = redact_and_recheck(text)
    assert "Fictional Person" in result.cleaned_text
    assert "Fictional Person" not in repr(result)
    assert result.recheck.unassessed_categories == ("person_name", "street_address", "other_identifiers")
    assert not result.privacy_cleared


@pytest.mark.parametrize("text,status", [("", "insufficient_text"), (" \n\t", "insufficient_text"),
    (None, "unavailable"), (123, "unavailable"), ("x" * 10001, "unavailable")])
def test_empty_invalid_or_oversized_input_never_runs_redactor(monkeypatch, text, status):
    redactor = Mock()
    monkeypatch.setattr(tool, "redact", redactor)
    result = redact_and_recheck(text)
    assert result.status == status and result.cleaned_text is None
    redactor.assert_not_called()


def test_expansion_past_checker_size_limit_returns_no_copy():
    result = redact_and_recheck("a@b.co " * 1400)
    assert result.status == "unavailable" and result.cleaned_text is None


def test_successful_recheck_is_required_even_if_redactor_returns_a_copy(monkeypatch):
    # A broken/no-op redactor must not be treated as successful cleaning.
    monkeypatch.setattr(tool, "redact", lambda text: RedactionResult(text, []))
    result = redact_and_recheck("Contact person@example.invalid")
    assert result.status == "identifiers_remain"
    assert result.recheck.possible_identifying_details
    assert result.cleaned_text is None and not result.supported_patterns_clear
    assert "person@example.invalid" not in result.model_dump_json()


def test_recheck_failure_or_exception_does_not_return_copy_or_diagnostics(monkeypatch, caplog):
    monkeypatch.setattr(tool, "check_identifying_details", lambda text: IdentifyingDetailResult(status="unavailable"))
    result = redact_and_recheck("Contact 0770000000")
    assert result.status == "unavailable" and result.cleaned_text is None
    def fail(*args):
        raise RuntimeError("private-text-or-credential")
    monkeypatch.setattr(tool, "check_identifying_details", fail)
    result = redact_and_recheck("Contact 0770000000")
    assert result.status == "unavailable" and result.cleaned_text is None
    assert "private-text" not in result.model_dump_json() and not caplog.text


@pytest.mark.parametrize("replacement", [
    SimpleNamespace(type="UNKNOWN", count=1), SimpleNamespace(type="PHONE", count=True),
    SimpleNamespace(type="PHONE", count=0),
])
def test_invalid_replacement_metadata_never_returns_text(monkeypatch, replacement):
    monkeypatch.setattr(tool, "redact", lambda text: SimpleNamespace(text="[PHONE_1]", replacements=[replacement]))
    result = redact_and_recheck("Contact 0770000000")
    assert result.status == "unavailable" and result.cleaned_text is None


def test_redactor_exception_is_sanitized(monkeypatch, caplog):
    monkeypatch.setattr(tool, "redact", Mock(side_effect=RuntimeError("private-diagnostic")))
    result = redact_and_recheck("Contact 0770000000")
    assert result.status == "unavailable" and result.cleaned_text is None
    assert "private-diagnostic" not in result.model_dump_json() and not caplog.text


def test_result_cannot_claim_success_without_recheck_or_return_failed_copy():
    with pytest.raises(ValidationError):
        RedactionRecheckResult(status="partial", cleaned_text="unchecked")
    with pytest.raises(ValidationError):
        RedactionRecheckResult(status="unavailable", cleaned_text="unchecked")
