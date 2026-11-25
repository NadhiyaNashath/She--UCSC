"""Fictional fixtures only; never include input/output values in failure messages."""

from dataclasses import asdict
import json
import logging

import pytest

from app.modules.reports.service import redact, redact_names_with_model_pending


def _check(condition: bool) -> None:
    # Avoid pytest's value introspection printing identifiers/report text.
    if not condition:
        raise AssertionError("redaction_expectation_failed")


def _phone() -> str:
    return "077" + "0" * 7


def _numerals(text: str, start: int) -> str:
    return text.translate(str.maketrans({str(d): chr(start + d) for d in range(10)}))


def _phone_cases() -> list[str]:
    return [
        _phone(), "077 0000000", "077-000-0000", "077.000.0000", "(077) 000 0000",
        "+94 77 000 0000", "94 77 000 0000", "0094 77 000 0000",
        "+94 (0)77 000 0000", "(+94) (77) 000-0000",
        "011 2000000", "(011) 200-0000", "+94 11 200 0000", "94.11.200.0000",
        _numerals(_phone(), 0x0DE6), _numerals(_phone(), 0x0BE6),
        _numerals("+94 77 000 0000", 0x0DE6), _numerals("011 2000000", 0x0BE6),
    ]


@pytest.mark.parametrize("case_index", range(18))
def test_phone_forms(case_index):
    result = redact(_phone_cases()[case_index])
    _check(result.text == "[PHONE_1]")
    _check([asdict(item) for item in result.replacements] == [{"type": "PHONE", "count": 1}])


def _id_cases() -> list[str]:
    return [
        "955501234V", "955501234v", "955501234X", "95 550 1234 v",
        "199555001234", "1995 550 01234", "1 9 9 5 5 5 0 0 1 2 3 4",
        _numerals("955501234v", 0x0DE6), _numerals("199555001234", 0x0BE6),
    ]


@pytest.mark.parametrize("case_index", range(9))
def test_nic_shapes_not_eligibility_validation(case_index):
    result = redact(_id_cases()[case_index])
    _check(result.text == "[ID_1]")
    _check([asdict(item) for item in result.replacements] == [{"type": "ID", "count": 1}])


def test_repeats_formats_digits_and_email_domain_case_share_labels():
    parts = [_phone(), "+94 77 000 0000", _numerals(_phone(), 0x0BE6),
             "955501234v", "95 550 1234 V", "199555001234", "1995 550 01234",
             "fixture@example.test", "fixture@EXAMPLE.TEST"]
    result = redact(" / ".join(parts))
    expected = ["[PHONE_1]"] * 3 + ["[ID_1]"] * 2 + ["[ID_2]"] * 2 + ["[EMAIL_1]"] * 2
    _check(result.text == " / ".join(expected))
    _check({item.type: item.count for item in result.replacements} == {"PHONE": 3, "ID": 4, "EMAIL": 2})


def test_distinct_values_have_per_type_numbers_and_no_global_state():
    parts = [_phone(), "011 2000000", "955501234V", "199555001234",
             "fixture.one@example.test", "fixture.two@example.test"]
    result = redact("; ".join(parts))
    _check(result.text == "; ".join(["[PHONE_1]", "[PHONE_2]", "[ID_1]", "[ID_2]", "[EMAIL_1]", "[EMAIL_2]"]))
    _check(redact(_phone()).text == "[PHONE_1]")


def test_email_precedence_and_punctuation():
    address = _phone() + "+fixture@example.test"
    result = redact("(" + address + "), fixture.two@example.test.")
    _check(result.text == "([EMAIL_1]), [EMAIL_2].")
    _check([asdict(item) for item in result.replacements] == [{"type": "EMAIL", "count": 2}])


def test_existing_placeholders_do_not_collide_and_second_pass_is_unchanged():
    result = redact("[PHONE_2] [EMAIL_3] [ID_4] [PERSON_1] " + _phone())
    _check(result.text == "[PHONE_2] [EMAIL_3] [ID_4] [PERSON_1] [PHONE_3]")
    again = redact(result.text)
    _check(again.text == result.text and again.replacements == [])


def test_multilingual_context_preserved_without_normalizing_narrative_digits():
    for prefix in ["Fictional fixture: ", "\u0d85\u0d9a: ", "\u0ba4\u0bae: ", "meka fictional: "]:
        result = redact(prefix + _phone() + "; " + "955501234V")
        _check(result.text == prefix + "[PHONE_1]; [ID_1]")
    outside = _numerals("10", 0x0DE6) + ":" + _numerals("30", 0x0BE6)
    _check(redact(outside).text == outside)


def _non_identifiers() -> list[str]:
    return [
        "10.30 pm; 10:30 am; 22:45", "2026-11-25; 25/11/2026; 25.11.2026",
        "Rs. 1,250.00; LKR 500; 10.50 rupees", "Bus 138; route 07; bus 120/1",
        "Fictional Library, 12 Example Road", "12 Example Road, building 7",
        "1234567890123", "A199555001234B", "A0770000000B", "2026 11 25",
        "[PHONE_1] [EMAIL_1] [ID_1] [PERSON_1]", "", "\n\t",
    ]


@pytest.mark.parametrize("case_index", range(13))
def test_non_identifiers_are_preserved(case_index):
    value = _non_identifiers()[case_index]
    result = redact(value)
    _check(result.text == value and result.replacements == [])


def test_metadata_repr_and_logs_never_include_matched_values(caplog, capsys):
    parts = [_phone(), "fixture@example.test", "955501234V", "199555001234"]
    with caplog.at_level(logging.DEBUG):
        result = redact("; ".join(parts))
    metadata = json.dumps([asdict(item) for item in result.replacements])
    captured = capsys.readouterr()
    for value in parts:
        _check(value not in metadata and value not in repr(result))
        _check(value not in caplog.text and value not in captured.out and value not in captured.err)
    _check(all(set(asdict(item)) == {"type", "count"} for item in result.replacements))
    _check(not caplog.records)


def test_name_model_placeholder_fails_closed_without_echo_or_call(caplog):
    marker = "[REDACTED] Fictional marker."
    try:
        redact_names_with_model_pending(marker)
    except NotImplementedError as error:
        _check(str(error) == "name_redaction_not_implemented" and marker not in str(error))
    else:
        raise AssertionError("name_redaction_must_not_pass_through")
    _check(not caplog.records)


def test_invalid_input_error_is_fixed_and_has_no_value():
    for value in [None, 42, {}, []]:
        try:
            redact(value)
        except ValueError as error:
            _check(str(error) == "redaction_text_required")
        else:
            raise AssertionError("invalid_redaction_input_accepted")
