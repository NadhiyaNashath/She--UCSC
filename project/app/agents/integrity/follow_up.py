"""Prepare fixed question suggestions; issuing questions belongs to the workflow."""

from typing import Literal

from pydantic import Field, model_validator

from app.agents.integrity.missing_information import (
    InformationField, InformationModel, MissingInformationResult,
)

_QUESTIONS: dict[InformationField, str] = {
    "incident_description": "Could you briefly describe what happened?",
    "incident_time": "Roughly when did this happen?",
    "approximate_location": "Which area did this happen in? An approximate location is enough.",
}


class FollowUpSuggestion(InformationModel):
    field: InformationField
    question: str = Field(max_length=200)

    @model_validator(mode="after")
    def fixed_question(self):
        if self.question != _QUESTIONS[self.field]:
            raise ValueError("invalid_follow_up_suggestion")
        return self


class FollowUpSuggestionResult(InformationModel):
    status: Literal["checked", "partial", "not_checked", "unavailable"]
    suggestions: tuple[FollowUpSuggestion, ...] = Field(default=(), max_length=3)
    unassessed_fields: tuple[InformationField, ...] = (
        "incident_description", "incident_time", "approximate_location",
    )
    # Saved fields may be empty even when the narrative already answers them.
    requires_report_review: Literal[True] = True
    delivery: Literal["suggestions_only"] = "suggestions_only"

    @model_validator(mode="after")
    def consistent_suggestions(self):
        fields = [suggestion.field for suggestion in self.suggestions]
        if len(fields) != len(set(fields)) or set(fields).intersection(self.unassessed_fields):
            raise ValueError("invalid_follow_up_fields")
        if self.status in ("not_checked", "unavailable") and self.suggestions:
            raise ValueError("follow_up_not_assessed")
        if self.status == "checked" and self.unassessed_fields:
            raise ValueError("follow_up_check_incomplete")
        return self


def suggest_follow_up_questions(information: MissingInformationResult) -> FollowUpSuggestionResult:
    """Map confirmed gaps to suggestions without reading or interpreting report text.

    No questions for unknown fields, duplicate/spam accusations or identifiers.
    This does not issue question sets, send messages, write answers, translate,
    or decide that a question must actually be asked.
    """
    try:
        information = MissingInformationResult.model_validate(information.model_dump(warnings=False))
        if information.status in ("not_checked", "unavailable"):
            return FollowUpSuggestionResult(status=information.status)
        return FollowUpSuggestionResult(
            status=information.status,
            suggestions=tuple(
                FollowUpSuggestion(field=field, question=question)
                for field, question in _QUESTIONS.items() if field in information.missing_fields
            ),
            unassessed_fields=information.unassessed_fields,
        )
    except Exception:
        # Invalid tool output or diagnostics must never become user questions.
        return FollowUpSuggestionResult(status="unavailable")
