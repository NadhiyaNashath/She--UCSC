"""Questions are fixed suggestions for known gaps, never automatic requests."""

import pytest
from pydantic import ValidationError

from app.agents.integrity.follow_up import (
    FollowUpSuggestion, FollowUpSuggestionResult, suggest_follow_up_questions,
)
from app.agents.integrity.missing_information import (
    MissingInformationResult, ReportInformation, check_missing_information,
)


@pytest.mark.parametrize("field,question", [
    ("incident_description", "Could you briefly describe what happened?"),
    ("incident_time", "Roughly when did this happen?"),
    ("approximate_location", "Which area did this happen in? An approximate location is enough."),
])
def test_each_confirmed_gap_has_one_fixed_question(field, question):
    result = suggest_follow_up_questions(MissingInformationResult(
        status="checked", missing_fields=(field,), unassessed_fields=()))
    assert result.status == "checked"
    assert [(item.field, item.question) for item in result.suggestions] == [(field, question)]
    assert result.requires_report_review
    assert result.delivery == "suggestions_only"


def test_all_three_gaps_produce_unique_questions_in_a_stable_order():
    source = MissingInformationResult(status="checked", unassessed_fields=(), missing_fields=(
        "approximate_location", "incident_description", "incident_time", "incident_time"))
    before = source.model_dump_json()
    result = suggest_follow_up_questions(source)
    assert [item.field for item in result.suggestions] == [
        "incident_description", "incident_time", "approximate_location"]
    assert len(result.suggestions) == 3
    assert source.model_dump_json() == before


def test_partial_check_only_suggests_questions_for_confirmed_missing_fields():
    source = check_missing_information("", ReportInformation(incident_time_provided=True))
    result = suggest_follow_up_questions(source)
    assert result.status == "partial"
    assert [item.field for item in result.suggestions] == ["incident_description"]
    assert result.unassessed_fields == ("approximate_location",)


def test_unknown_metadata_does_not_generate_questions():
    result = suggest_follow_up_questions(check_missing_information("Someone followed me."))
    assert result.status == "partial" and not result.suggestions
    assert result.unassessed_fields == ("incident_time", "approximate_location")


def test_all_fields_present_produces_no_questions():
    result = suggest_follow_up_questions(check_missing_information("Someone followed me.",
        ReportInformation(incident_time_provided=True, approximate_location_provided=True)))
    assert result.status == "checked" and not result.suggestions


@pytest.mark.parametrize("status", ["not_checked", "unavailable"])
def test_unperformed_checks_do_not_generate_questions(status):
    result = suggest_follow_up_questions(MissingInformationResult(status=status))
    assert result.status == status and not result.suggestions


@pytest.mark.parametrize("source", [None, {}, MissingInformationResult.model_construct(
    status="checked", missing_fields=("private-report-content",), unassessed_fields=())])
def test_invalid_input_is_sanitized(source):
    result = suggest_follow_up_questions(source)
    assert result.status == "unavailable" and not result.suggestions
    assert "private-report-content" not in result.model_dump_json()


def test_narrative_is_never_copied_and_does_not_automatically_issue_questions():
    source = check_missing_information("A fictional incident yesterday evening near the station.",
        ReportInformation(incident_time_provided=False, approximate_location_provided=False))
    result = suggest_follow_up_questions(source)
    assert len(result.suggestions) == 2
    assert result.requires_report_review  # Narrative may already answer both.
    assert "fictional" not in result.model_dump_json()
    assert "station" not in result.model_dump_json()


def test_arbitrary_question_text_and_unassessed_field_questions_are_rejected():
    with pytest.raises(ValidationError):
        FollowUpSuggestion(field="incident_time", question="Give your phone number.")
    with pytest.raises(ValidationError):
        FollowUpSuggestionResult(status="partial", suggestions=(FollowUpSuggestion(
            field="incident_time", question="Roughly when did this happen?"),))
