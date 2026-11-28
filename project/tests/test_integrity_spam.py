"""Structural spam signals are review hints, with no model or identity lookup."""

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.spam import SpamPolicy, check_spam_patterns

NOW = datetime(2026, 11, 27, 12, tzinfo=UTC)
TEXT = "Someone followed me near the fictional bus stop."


def report(identifier="current", text=TEXT, **fields):
    return DuplicateReport(id=identifier, country="lk", region="western", redacted_text=text, **fields)


def check(current, *previous, **options):
    return check_spam_patterns(DuplicateContext(current=current, previous_reports=previous), **options)


@pytest.mark.parametrize("text", [TEXT, "Help me!!", "I was scared and I ran away.",
    "Someone followed me. I did not see a number plate.",
    "බස් නැවතුම අසල පුද්ගලයෙක් මා පසුපස පැමිණියා.",
    "பேருந்து நிறுத்தம் அருகில் ஒருவர் என்னைப் பின்தொடர்ந்தார்.",
    "mata baya una near the bus stop"])
def test_normal_short_urgent_and_multilingual_reports_are_not_spam_by_language_or_style(text):
    result = check(report(text=text))
    assert not result.possible_spam
    assert result.status == "partial" and result.burst_status == "not_checked"


def test_long_repeated_alphanumeric_run_is_a_review_signal():
    result = check(report(text="x" * 12))
    assert result.signals == ("repeated_characters",)
    assert not check(report(text="x" * 11)).possible_spam
    assert "repeated_characters" in check(report(text="aaaaaaaaaaaaaaaaaaaaa")).signals


@pytest.mark.parametrize("text,signal", [
    ("aaaaaaaaaaaaaa bbbbbbbbbbbb cccccccc aaaaaaa", "repeated_characters"),
    ("aaaa bbbb cccc dddd eeee ffff", "repeated_characters"),
    ("cat cat cat cat dog dog dog dog", "repeated_words"),
    ("CAT cat, cat cat DOG dog dog dog", "repeated_words"),
])
def test_grouped_repetition_examples_are_flags_not_rejections(text, signal):
    result = check(report(text=text))
    assert signal in result.signals and result.possible_spam
    assert text not in result.model_dump_json()


@pytest.mark.parametrize("text", [
    "aaaa bbbb cccc dddd eeee fff", "cat cat cat dog dog dog dog",
    "cat cat cat cat dog dog bird fish",
    "aaaa bbbb cccc dddd eeee ffff A fictional incident near the bus station with many people waiting.",
])
def test_grouped_repetition_requires_minimum_length_dominance_and_repeats(text):
    assert not check(report(text=text)).possible_spam


def test_grouped_repetition_thresholds_are_configurable():
    text = "aaaaaaaaaaaaaa bbbbbbbbbbbb cccccccc aaaaaaa"
    result = check(report(text=text), policy=SpamPolicy(repeated_character_count=50, repeated_character_group_total=50))
    assert not result.possible_spam
    result = check(report(text="cat cat cat cat dog dog dog dog"), policy=SpamPolicy(small_vocabulary_minimum=10))
    assert not result.possible_spam


def test_urgent_punctuation_is_not_a_repeated_character_spam_signal():
    assert not check(report(text="Help me" + "!" * 100)).possible_spam


def test_heavily_repeated_word_is_detected_without_repeating_it_in_output():
    result = check(report(text="fictionalword " * 20))
    assert result.signals == ("repeated_words",)
    assert "fictionalword" not in result.model_dump_json()


def test_repetition_inside_a_longer_meaningful_report_does_not_dominate():
    text = "help " * 5 + "Someone followed me and I walked toward the fictional station where people were waiting."
    assert not check(report(text=text)).possible_spam


def test_single_word_below_word_threshold_does_not_trigger_a_passage_signal():
    assert not check(report(text="help " * 19)).possible_spam


def test_repeated_multiword_passage_is_detected():
    result = check(report(text=("Someone followed me outside the fictional station. " * 4)))
    assert result.signals == ("repeated_passages",)


def test_short_repeated_quote_inside_a_larger_report_is_not_enough():
    text = ("Someone repeatedly said come over here now come over here now. "
            "I left the fictional station and reported what happened afterwards.")
    assert not check(report(text=text)).possible_spam


def test_numeric_details_are_not_stripped_to_manufacture_repeated_passages():
    text = " ".join(f"A fictional vehicle arrived at platform {i}." for i in range(10))
    assert not check(report(text=text)).possible_spam


def test_excessive_links_are_counted_without_returning_urls():
    text = " ".join(f"https://example.invalid/private-{i}" for i in range(5))
    result = check(report(text=text))
    assert "excessive_links" in result.signals and result.link_count == 5
    assert "example.invalid" not in result.model_dump_json()
    assert not check(report(text="See https://example.invalid/evidence for context.")).possible_spam


def test_www_and_uppercase_http_links_are_counted():
    result = check(report(text="www.example.invalid/a HTTPS://example.invalid/b "
        "http://example.invalid/c www.example.invalid/d https://example.invalid/e"))
    assert result.link_count == 5 and "excessive_links" in result.signals


@pytest.mark.parametrize("text", ["", " \n\t ", "...!!!", "[PHONE_1] " * 25])
def test_empty_or_redaction_only_text_is_not_spam_evidence(text):
    result = check(report(text=text))
    assert result.status == "insufficient_text" and not result.possible_spam


def test_redaction_placeholders_do_not_create_word_repetition():
    text = "[PHONE_1] " * 25 + TEXT
    assert not check(report(text=text)).possible_spam


def test_withdrawn_current_report_is_not_assessed():
    assert check(report(text="x" * 30, withdrawn=True)).status == "not_checked"


def burst_reports(count=4):
    return tuple(report(f"previous-{i}", received_at=NOW - timedelta(seconds=i + 1), grid_id="grid-1")
                 for i in range(count))


def test_five_matching_submissions_in_five_minutes_and_same_grid_are_a_possible_burst():
    current = report(received_at=NOW, grid_id="grid-1")
    result = check(current, *burst_reports())
    assert result.signals == ("similar_report_burst",)
    assert result.burst_report_count == 5 and result.burst_status == "checked"
    assert result.status == "checked"
    assert TEXT not in result.model_dump_json()


def test_a_duplicate_pair_alone_is_not_spam():
    result = check(report(received_at=NOW, grid_id="grid-1"), *burst_reports(1))
    assert result.burst_report_count == 2 and not result.possible_spam


def test_burst_window_boundaries_and_timezones():
    current = report(received_at=NOW, grid_id="grid-1")
    local = NOW.astimezone(timezone(timedelta(hours=5, minutes=30)))
    result = check(current,
        report("boundary", received_at=local - timedelta(minutes=5), grid_id="grid-1"),
        report("old", received_at=NOW - timedelta(minutes=5, seconds=1), grid_id="grid-1"),
        report("future", received_at=NOW + timedelta(seconds=1), grid_id="grid-1"))
    assert result.burst_report_count == 2


def test_burst_uses_submission_time_not_the_incident_date():
    result = check(report(received_at=NOW, grid_id="grid-1"),
        report("old-submission", received_at=NOW - timedelta(days=1), grid_id="grid-1",
               incident_at=NOW))
    assert result.burst_report_count == 1


def test_self_repeated_ids_withdrawn_and_foreign_reports_do_not_inflate_burst():
    current = report(received_at=NOW, grid_id="grid-1")
    candidate = burst_reports(1)[0]
    foreign = candidate.model_copy(update={"id": "foreign", "region": "southern"})
    withdrawn = candidate.model_copy(update={"id": "withdrawn", "withdrawn": True})
    other_area = candidate.model_copy(update={"id": "other-area", "grid_id": "grid-2"})
    result = check(current, current, candidate, candidate, foreign, withdrawn, other_area)
    assert result.burst_report_count == 2 and not result.possible_spam


def test_different_text_is_not_counted_in_a_similar_report_burst():
    result = check(report(received_at=NOW, grid_id="grid-1"),
        *[item.model_copy(update={"redacted_text": f"Different report {i}"})
          for i, item in enumerate(burst_reports(10))])
    assert result.burst_report_count == 1 and not result.possible_spam


def test_districts_can_be_compared_without_creating_grid_points():
    result = check(report(received_at=NOW, district_id="district-1"),
        report("prior", received_at=NOW, district_id="district-1"))
    assert result.burst_report_count == 2 and result.burst_status == "checked"


@pytest.mark.parametrize("metadata", [{}, {"received_at": NOW}, {"grid_id": "grid-1"}])
def test_missing_current_time_or_area_keeps_burst_unchecked(metadata):
    result = check(report(**metadata), *burst_reports())
    assert result.burst_status == "not_checked" and result.status == "partial"
    assert not result.possible_spam


def test_unknown_candidate_time_or_incomparable_area_marks_partial_evidence():
    result = check(report(received_at=NOW, grid_id="grid-1"),
        report("unknown-time", grid_id="grid-1"),
        report("district-only", received_at=NOW, district_id="district-1"))
    assert result.burst_report_count == 1 and result.burst_status == "partial"
    assert not result.possible_spam


def test_truncated_history_is_disclosed_and_known_burst_evidence_is_still_flagged():
    result = check_spam_patterns(DuplicateContext(current=report(received_at=NOW, grid_id="grid-1"),
        previous_reports=burst_reports(), candidates_truncated=True))
    assert result.possible_spam and result.status == "partial"
    assert result.candidates_truncated


def test_policy_thresholds_can_be_adjusted_without_mutating_input():
    current = report(text="https://example.invalid/a https://example.invalid/b https://example.invalid/c")
    context = DuplicateContext(current=current)
    before = context.model_dump_json()
    assert not check_spam_patterns(context).possible_spam
    assert check_spam_patterns(context, policy=SpamPolicy(link_minimum=3)).possible_spam
    assert context.model_dump_json() == before


@pytest.mark.parametrize("policy", [{"burst_window": timedelta(0)}, {"burst_minimum": True},
    {"repetition_fraction": float("nan")}, {"link_minimum": -1}, {"burst_minimum": 502}])
def test_invalid_policy_is_rejected(policy):
    with pytest.raises(ValidationError):
        SpamPolicy(**policy)
