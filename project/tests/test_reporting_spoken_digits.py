"""Fictional spoken-number fixtures; fixed failures never print private input."""

from dataclasses import asdict
import json
import logging

import pytest

from app.modules.reports.service import redact


def _check(condition):
    if not condition:
        raise AssertionError("spoken_redaction_expectation_failed")


def _examples():
    # Also documented for review; these are authored fixtures, not recordings.
    return [
        ("bus number two seven six", "bus number two seven six"),
        ("I was five minutes late", "I was five minutes late"),
        ("two men were there and one of them left", "two men were there and one of them left"),
        ("my number is zero seven seven, double zero, one two three four", "my number is [PHONE_1]"),
        ("call me on oh seven oh two two two three three three", "call me on [PHONE_1]"),
        ("mama kiwwa zero seven seven triple zero double zero double zero kiyala", "mama kiwwa [PHONE_1] kiyala"),
        ("zero seven seven. zero zero zero zero zero zero zero", "[PHONE_1]"),
        ("seven seven zero, zero zero zero, zero", "seven seven zero, zero zero zero, zero"),
        ("seven seven zero, zero zero zero, zero zero zero", "[PHONE_1]"),
        ("plus nine four seven seven triple zero double zero double zero", "[PHONE_1]"),
        ("nine four seven seven triple zero double zero double zero", "[PHONE_1]"),
        ("o-double-seven-triple-zero-double-zero-double-zero", "[PHONE_1]"),
        ("zero um seven uh seven erm triple zero double zero double zero", "[PHONE_1]"),
        ("ZERO SEVEN SEVEN TRIPLE ZERO DOUBLE ZERO DOUBLE ZERO", "[PHONE_1]"),
        ("zero zero nine four seven seven triple zero double zero double zero", "[PHONE_1]"),
        ("zero seven seven triple zero double zero double zero.", "[PHONE_1]."),
        ("zero seven seven\ntriple zero double zero double zero", "[PHONE_1]"),
        ("zero seven seven; triple zero double zero double zero", "zero seven seven; triple zero double zero double zero"),
        ("double triple zero seven seven zero zero zero zero zero", "double triple zero seven seven zero zero zero zero zero"),
        ("plus one two three four five six seven eight nine", "plus one two three four five six seven eight nine"),
        ("zero seven seven zero zero zero zero zero", "zero seven seven zero zero zero zero zero"),
        ("zero seven seven zero zero zero zero zero zero zero zero zero zero zero", "zero seven seven zero zero zero zero zero zero zero zero zero zero zero"),
        ("zero seven seven seventy zero zero zero zero", "zero seven seven seventy zero zero zero zero"),
        ("zero seven seven um hello zero zero zero zero zero zero zero", "zero seven seven um hello zero zero zero zero zero zero zero"),
        ("time was two seven six and cost was five rupees", "time was two seven six and cost was five rupees"),
    ]


@pytest.mark.parametrize("case_index", range(25))
def test_spoken_and_borderline_examples(case_index):
    source, expected = _examples()[case_index]
    result = redact(source)
    _check(result.text == expected)
    expected_count = expected.count("[PHONE_1]")
    summaries = [asdict(item) for item in result.replacements]
    _check(summaries == ([{"type": "PHONE", "count": expected_count}] if expected_count else []))


def test_complete_spoken_numeric_national_and_international_share_number():
    forms = [
        "zero seven seven triple zero double zero double zero", "077" + "0" * 7,
        "plus nine four seven seven triple zero double zero double zero",
        "seven seven zero zero zero zero zero zero zero",
        "zero double seven triple zero double zero double zero",
    ]
    result = redact(" / ".join(forms))
    _check(result.text == " / ".join(["[PHONE_1]"] * len(forms)))
    _check([asdict(item) for item in result.replacements] == [{"type": "PHONE", "count": len(forms)}])


def test_distinct_and_incomplete_numbers_do_not_alias_and_state_does_not_leak():
    complete = "zero seven seven triple zero double zero double zero"
    incomplete = "zero seven seven double zero one two three four"
    result = redact(complete + " / " + incomplete + " / " + incomplete)
    _check(result.text == "[PHONE_1] / [PHONE_2] / [PHONE_2]")
    _check(redact(incomplete).text == "[PHONE_1]")


def test_spoken_numbers_reserve_labels_and_do_not_scan_inside_email():
    spoken = "zero seven seven triple zero double zero double zero"
    result = redact("[PHONE_3] " + spoken)
    _check(result.text == "[PHONE_3] [PHONE_4]")
    _check(redact(result.text).text == result.text)
    email = "zero-seven-seven-zero-zero-zero-zero-zero-zero-zero@example.test"
    _check(redact(email).text == "[EMAIL_1]")
    _check(redact("one two three four five six seven eight one@example.test").text == "one two three four five six seven eight [EMAIL_1]")


def test_sinhala_and_tamil_number_words_are_out_of_scope():
    # Candidate prefixes are deliberately not transformed before fluent review.
    for text in ("\u0db6\u0dd2\u0d82\u0daf\u0dd4\u0dc0 \u0dc4\u0dad \u0dc4\u0dad",
                 "\u0baa\u0bc2\u0b9c\u0bcd\u0b9c\u0bbf\u0baf\u0bae\u0bcd \u0b8f\u0bb4\u0bc1 \u0b8f\u0bb4\u0bc1"):
        result = redact(text)
        _check(result.text == text and result.replacements == [])


def test_spoken_words_never_enter_metadata_repr_or_logs(caplog, capsys):
    source = "zero seven seven triple zero double zero double zero"
    with caplog.at_level(logging.DEBUG):
        result = redact(source)
    metadata = json.dumps([asdict(item) for item in result.replacements])
    captured = capsys.readouterr()
    for text in (source, "seven", "triple", "double"):
        _check(text not in metadata and text not in repr(result))
        _check(text not in caplog.text + captured.out + captured.err)
    _check(not caplog.records)


def test_punctuation_joins_only_pure_nine_or_ten_digit_fragments():
    for separator in (". ", ", ", "? "):
        source = "zero seven seven" + separator + "zero zero zero zero zero zero zero"
        _check(redact(source).text == "[PHONE_1]")
    preserved = [
        "I took bus two seven six. Then zero zero zero people got on",
        "zero seven seven. hello zero zero zero zero zero zero zero",
        "zero seven seven? um zero zero zero zero zero zero zero",
        "zero seven seven. zero zero zero",
        "plus nine four seven seven, triple zero double zero double zero",
    ]
    for source in preserved:
        _check(redact(source).text == source)


def test_spoken_twelve_digit_id_reuses_numeric_id_label_and_has_safe_summary(caplog):
    spoken = "one nine nine five five five zero zero one two three four"
    result = redact(spoken + " / " + spoken + " / " + "199555001234")
    _check(result.text == "[ID_1] / [ID_1] / [ID_1]")
    metadata = json.dumps([asdict(item) for item in result.replacements])
    _check([asdict(item) for item in result.replacements] == [{"type": "ID", "count": 3}])
    _check(spoken not in metadata + repr(result) + caplog.text)
    punctuated = "one nine nine five. five five zero zero one two three four"
    _check(redact(punctuated).text == punctuated)


def test_spoken_old_nic_letter_is_not_recognized_as_id():
    result = redact("nine five five five zero one two three four vee")
    _check(result.text == "[PHONE_1] vee")
    _check(all(item.type != "ID" for item in result.replacements))
