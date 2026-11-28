"""Presence checks only: missing structured information is not evidence of falsity."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool, model_validator

InformationField = Literal["incident_description", "incident_time", "approximate_location"]
_FIELDS: tuple[InformationField, ...] = ("incident_description", "incident_time", "approximate_location")
_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z0-9_]*\]", re.IGNORECASE)
_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)


class InformationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class ReportInformation(InformationModel):
    """True = supplied, False = confirmed absent, None = not available to this checker."""

    incident_time_provided: StrictBool | None = None
    approximate_location_provided: StrictBool | None = None


class MissingInformationResult(InformationModel):
    status: Literal["checked", "partial", "not_checked", "unavailable"]
    assessment_scope: Literal["presence_only"] = "presence_only"
    missing_fields: tuple[InformationField, ...] = ()
    unassessed_fields: tuple[InformationField, ...] = _FIELDS

    @model_validator(mode="after")
    def consistent_fields(self):
        if set(self.missing_fields).intersection(self.unassessed_fields):
            raise ValueError("missing_field_was_not_assessed")
        if self.status == "checked" and self.unassessed_fields:
            raise ValueError("information_check_incomplete")
        if self.status in ("not_checked", "unavailable") and self.missing_fields:
            raise ValueError("information_not_assessed")
        return self

    @property
    def needs_more_information(self) -> bool:
        return bool(self.missing_fields)


def check_missing_information(
    redacted_text: str, information: ReportInformation | None = None,
) -> MissingInformationResult:
    """Check description presence and explicitly supplied structured-field availability.

    No text interpretation, location inference, timestamp creation, model call,
    follow-up request, database write or truth/evidence-quality judgement.
    """
    if not isinstance(redacted_text, str) or len(redacted_text) > 10_000:
        return MissingInformationResult(status="unavailable")
    try:
        metadata = ReportInformation() if information is None else ReportInformation.model_validate(
            information.model_dump(warnings=False))
        text = _URL.sub("", _PLACEHOLDER.sub("", redacted_text))
        # This only establishes that some descriptive text exists. It cannot
        # establish what happened, specificity, clarity, severity or credibility.
        provided = {
            "incident_description": any(character.isalpha() for character in text),
            "incident_time": metadata.incident_time_provided,
            "approximate_location": metadata.approximate_location_provided,
        }
        missing = tuple(field for field in _FIELDS if provided[field] is False)
        unknown = tuple(field for field in _FIELDS if provided[field] is None)
        return MissingInformationResult(status="partial" if unknown else "checked",
                                        missing_fields=missing, unassessed_fields=unknown)
    except Exception:
        return MissingInformationResult(status="unavailable")
