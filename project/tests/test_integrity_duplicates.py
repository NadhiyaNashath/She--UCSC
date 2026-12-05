"""Source/translation matches and conservative near-duplicate flags."""

from datetime import UTC, date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.agents.integrity.duplicates import (
    DuplicateContext, DuplicateReport, duplicate_match_key, find_possible_duplicates,
    normalize_report_text,
)

TEXT = "Someone followed me near the fictional bus stop."
SINHALA = "ඊයේ රාත්‍රියේ බස් නැවතුම අසලදී කෙනෙක් මා පසුපස ආවා."
TAMIL = "நேற்று இரவு பேருந்து நிறுத்தம் அருகில் ஒருவர் என்னைப் பின்தொடர்ந்தார்."
ENGLISH = "Someone followed me near the bus stop last night."
NOW = datetime(2026, 12, 5, 10, tzinfo=UTC)
NEAR_TEXT = "Someone followed me near the bus stop after sunset yesterday"


def report(identifier="current", text=TEXT, **fields):
    return DuplicateReport(id=identifier, country="lk", region="western", redacted_text=text, **fields)


def check(current, *previous, **options):
    return find_possible_duplicates(DuplicateContext(current=current, previous_reports=previous), **options)


def test_case_whitespace_and_unicode_canonical_equivalence():
    assert normalize_report_text("  SOMEONE\nfollowed\t me  ") == "someone followed me"
    assert normalize_report_text("caf\u00e9") == normalize_report_text("cafe\u0301")
    for text in ("බස් නැවතුම අසල", "பேருந்து நிறுத்தம் அருகில்"):
        assert normalize_report_text("  " + text + "\n") == text


def test_exact_normalized_match_is_only_a_possible_duplicate():
    result = check(report(), report("previous", "\nSOMEONE  followed me near the fictional bus stop.  "))
    assert result.status == "checked" and result.possible_duplicate
    assert [match.report_id for match in result.matches] == ["previous"]
    assert result.matches[0].time_comparison == "unavailable"
    assert result.matches[0].location_comparison == "unavailable"
    assert result.candidates_compared == 1
    assert TEXT not in result.model_dump_json()


@pytest.mark.parametrize("text", [
    "Someone did not follow me near the fictional bus stop.",
    "Someone didn't follow me near the fictional bus stop.",
    "Different incident",
])
def test_meaning_and_negation_are_not_removed(text):
    assert not check(report(), report("previous", text)).possible_duplicate


@pytest.mark.parametrize("text", [
    TEXT.replace(".", "!"),
    TEXT.replace(".", ""),
    "Someone followed me, near the fictional bus-stop...",
    "“Someone followed me near the fictional bus stop.”",
])
def test_punctuation_differences_still_match(text):
    assert check(report(), report("previous", text)).possible_duplicate


def test_punctuation_becomes_a_space_so_numbers_do_not_merge():
    assert duplicate_match_key("It was 1.5 km away") != duplicate_match_key("It was 15 km away")
    assert duplicate_match_key("at 10:30, near the gate") == duplicate_match_key("at 10 30 near the gate")


def test_normalize_report_text_still_preserves_punctuation_for_spam():
    assert normalize_report_text("Stop!") != normalize_report_text("Stop")


@pytest.mark.parametrize("text", [
    "ශ්‍රී ලංකාව",  # Sinhala, with a ZWJ conjunct
    "பேருந்து",               # Tamil, with vowel signs and virama
])
def test_sinhala_and_tamil_marks_and_joiners_are_kept(text):
    # Vowel signs, virama and the zero-width joiner are not punctuation.
    assert duplicate_match_key(text + ".") == normalize_report_text(text)
    without_joiner = text.replace("‍", "")
    if without_joiner != text:
        assert duplicate_match_key(text) != duplicate_match_key(without_joiner)


@pytest.mark.parametrize("text", ["", " \n\t ", "...!?", "[PHONE_1] [NAME_2]", "[name_1]"])
def test_empty_punctuation_or_redaction_only_text_is_not_matching_evidence(text):
    result = check(report(text=text), report("previous", text))
    assert result.status == "insufficient_text" and not result.possible_duplicate


def test_self_and_repeated_candidate_ids_are_not_double_counted():
    result = check(report(), report(), report("previous"), report("previous"))
    assert len(result.matches) == result.candidates_compared == 1


def test_uuid_case_does_not_cause_a_report_to_match_itself():
    identifier = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
    assert not check(report(identifier), report(identifier.upper())).possible_duplicate


def test_foreign_scope_and_withdrawn_candidates_are_ignored():
    foreign_country = report("country").model_copy(update={"country": "us"})
    foreign_region = report("region").model_copy(update={"region": "southern"})
    result = check(report(), foreign_country, foreign_region, report("withdrawn", withdrawn=True))
    assert result.status == "checked" and not result.possible_duplicate
    assert result.candidates_compared == 0


def test_current_withdrawn_report_is_not_checked():
    assert check(report(withdrawn=True), report("previous")).status == "not_checked"


def test_later_submissions_are_not_previous_reports():
    now = datetime(2026, 11, 27, 10, tzinfo=UTC)
    result = check(report(received_at=now), report("later", received_at=now + timedelta(seconds=1)))
    assert not result.possible_duplicate


def test_known_incident_times_must_be_within_the_window():
    now = datetime(2026, 11, 27, 10, tzinfo=UTC)
    result = check(report(incident_at=now), report("near", incident_at=now - timedelta(hours=24)),
                   report("old", incident_at=now - timedelta(hours=24, seconds=1)))
    assert [match.report_id for match in result.matches] == ["near"]
    assert result.matches[0].time_comparison == "incident_time"


def test_timezones_are_compared_as_instants():
    now = datetime(2026, 11, 27, 10, tzinfo=UTC)
    local = now.astimezone(timezone(timedelta(hours=5, minutes=30)))
    assert check(report(incident_at=now), report("same-time", incident_at=local),
                 time_window=timedelta(minutes=1)).possible_duplicate


def test_date_only_comparison_discloses_precision_and_keeps_near_midnight_candidates():
    result = check(report(incident_date=date(2026, 11, 27)),
        report("yesterday", incident_date=date(2026, 11, 26)),
        report("older", incident_date=date(2026, 11, 25)), time_window=timedelta(hours=2))
    assert [match.report_id for match in result.matches] == ["yesterday"]
    assert result.matches[0].time_comparison == "incident_date"


def test_unknown_time_does_not_invent_an_incident_timestamp():
    result = check(report(), report("previous", incident_at=datetime(2020, 1, 1, tzinfo=UTC)))
    assert result.possible_duplicate
    assert result.matches[0].time_comparison == "unavailable"


def test_exact_timestamp_can_supply_date_for_comparison_with_date_only_report():
    result = check(report(incident_at=datetime(2026, 11, 27, 10, tzinfo=UTC)),
                   report("old", incident_date=date(2020, 1, 1)))
    assert not result.possible_duplicate


def test_known_coarse_grids_and_districts_filter_different_places():
    result = check(report(grid_id="cell-1"), report("same", grid_id="cell-1"), report("other", grid_id="cell-2"))
    assert [match.report_id for match in result.matches] == ["same"]
    assert result.matches[0].location_comparison == "grid"
    assert not check(report(district_id="district-1"), report("other", district_id="district-2")).possible_duplicate


def test_different_location_precision_is_not_falsely_compared():
    result = check(report(grid_id="cell-1"), report("district", district_id="district-1"))
    assert result.possible_duplicate
    assert result.matches[0].location_comparison == "unavailable"


def test_no_match_is_limited_to_the_supplied_candidates():
    context = DuplicateContext(current=report(), previous_reports=(report("different", "Different report"),),
                               candidates_truncated=True)
    result = find_possible_duplicates(context)
    assert result.status == "checked" and result.candidates_truncated
    assert not result.possible_duplicate


def test_inputs_are_unchanged_and_private_fields_are_rejected():
    context = DuplicateContext(current=report(), previous_reports=(report("previous"),))
    before = context.model_dump_json()
    find_possible_duplicates(context)
    assert context.model_dump_json() == before
    for field in ("user_id", "owner_hash", "latitude", "longitude", "nic"):
        with pytest.raises(ValidationError):
            DuplicateReport(**{**report().model_dump(), field: "fictional"})
    with pytest.raises(ValidationError):
        report(incident_at=datetime(2026, 11, 27))


@pytest.mark.parametrize("window", [timedelta(0), timedelta(seconds=-1), 1, None])
def test_invalid_windows_are_rejected(window):
    with pytest.raises(ValueError, match="invalid_duplicate_time_window"):
        check(report(), time_window=window)


@pytest.mark.parametrize("source", [SINHALA, TAMIL])
@pytest.mark.parametrize("translated_is_current", [True, False])
def test_cross_language_match_compares_prepared_english_with_either_source(source, translated_is_current):
    translated = report(text=source, english_text=ENGLISH, incident_at=NOW, grid_id="cell-1")
    original_english = report("previous", ENGLISH, incident_at=NOW, grid_id="cell-1")
    if not translated_is_current:
        translated = translated.model_copy(update={"id": "previous"})
        original_english = original_english.model_copy(update={"id": "current"})
        translated, original_english = original_english, translated
    result = check(translated, original_english)
    assert result.possible_duplicate
    assert result.matches[0].match_method == "normalized"
    assert result.matches[0].location_comparison == "grid"
    assert ENGLISH not in result.model_dump_json() and source not in result.model_dump_json()


def test_sinhala_and_tamil_reports_can_match_via_their_english_translations():
    assert check(report(text=SINHALA, english_text=ENGLISH),
                 report("previous", TAMIL, english_text=ENGLISH)).possible_duplicate


def test_cross_language_exact_match_respects_known_area_and_time_restrictions():
    current = report(text=SINHALA, english_text=ENGLISH, grid_id="cell-1", incident_at=NOW)
    result = check(current,
        report("other-area", ENGLISH, grid_id="cell-2", incident_at=NOW),
        report("old", ENGLISH, grid_id="cell-1", incident_at=NOW-timedelta(hours=25)))
    assert not result.possible_duplicate


@pytest.mark.parametrize("text,expected", [
    ("Someone followed me near the bus stop after", True),  # 8 / 10 tokens
    ("Someone followed me near the bus stop", False),       # 7 / 10 tokens
])
def test_near_duplicate_jaccard_threshold_is_inclusive(text, expected):
    result = check(report(text=NEAR_TEXT, grid_id="cell-1", incident_at=NOW),
                   report("previous", text, grid_id="cell-1", incident_at=NOW))
    assert result.possible_duplicate is expected
    if expected:
        assert result.matches[0].match_method == "token_overlap"


def test_cross_language_near_duplicate_uses_translation_without_a_new_model_call():
    result = check(report(text=SINHALA, english_text=NEAR_TEXT, grid_id="cell-1", incident_at=NOW),
                   report("previous", "Someone followed me near the bus stop after sunset",
                          grid_id="cell-1", incident_at=NOW))
    assert result.possible_duplicate and result.matches[0].match_method == "token_overlap"


@pytest.mark.parametrize("fields", [
    {}, {"grid_id": "cell-1"}, {"incident_at": NOW},
    {"grid_id": "cell-2", "incident_at": NOW},
    {"grid_id": "cell-1", "incident_at": NOW-timedelta(hours=25)},
])
def test_near_matches_require_known_matching_time_and_coarse_area(fields):
    assert not check(report(text=NEAR_TEXT, grid_id="cell-1", incident_at=NOW),
                     report("previous", NEAR_TEXT + " again", **fields)).possible_duplicate


def test_near_match_supports_known_district_and_date_with_disclosed_precision():
    result = check(report(text=NEAR_TEXT, district_id="district-1", incident_date=NOW.date()),
                   report("previous", NEAR_TEXT + " again", district_id="district-1", incident_date=NOW.date()))
    assert result.possible_duplicate
    assert result.matches[0].time_comparison == "incident_date"
    assert result.matches[0].location_comparison == "district"


@pytest.mark.parametrize("text", [
    "Someone not followed me near the bus stop after sunset yesterday",
    "Someone didn't followed me near the bus stop after sunset yesterday",
])
def test_near_overlap_does_not_ignore_changed_negation(text):
    assert not check(report(text=NEAR_TEXT, grid_id="cell-1", incident_at=NOW),
                     report("previous", text, grid_id="cell-1", incident_at=NOW)).possible_duplicate


def test_near_overlap_does_not_ignore_different_numbers():
    assert not check(report(text=NEAR_TEXT + " 10", grid_id="cell-1", incident_at=NOW),
        report("previous", NEAR_TEXT + " 11", grid_id="cell-1", incident_at=NOW)).possible_duplicate


def test_four_word_generic_text_does_not_supply_enough_near_match_evidence():
    assert not check(report(text="Someone followed me yesterday", grid_id="cell-1", incident_at=NOW),
        report("previous", "Someone followed me yesterday evening", grid_id="cell-1", incident_at=NOW)).possible_duplicate


def test_placeholders_do_not_supply_near_match_tokens_for_short_reports():
    assert not check(report(text="[NAME_1] [PHONE_2] [ADDRESS_3] followed near gate",
                            grid_id="cell-1", incident_at=NOW),
        report("previous", "[NAME_1] [PHONE_2] [ADDRESS_3] followed near gate yesterday",
               grid_id="cell-1", incident_at=NOW)).possible_duplicate


def test_placeholder_only_translation_cannot_create_a_cross_language_match():
    assert not check(report(text=SINHALA, english_text="[NAME_1]"),
                     report("previous", "[NAME_1]")).possible_duplicate
    assert check(report(text="[NAME_1]", english_text=ENGLISH),
                 report("previous", ENGLISH)).status == "insufficient_text"


def test_translation_is_optional_bounded_and_not_in_repr():
    assert report().english_text is None
    assert ENGLISH not in repr(report(text=SINHALA, english_text=ENGLISH))
    with pytest.raises(ValidationError):
        report(english_text="x" * 10_001)
