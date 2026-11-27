"""Strict, database-aligned output for the incident-analysis stage."""

from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
)

from app.modules.reports.service import redact

IncidentType = Literal[
    "verbal_harassment",
    "physical_harassment",
    "stalking",
    "indecent_exposure",
    "sexual_assault",
    "assault",
    "threat",
    "theft",
    "unsafe_environment",
    "other",
    "unknown",
]
Severity = Literal["low", "medium", "high", "unknown"]
RedFlag = Literal[
    "sexual_violence",
    "weapon",
    "injury",
    "threat_to_life",
    "minor_involved",
    "repeated_offender",
    "in_danger_now",
]
MissingDetail = Literal["time", "location", "offender_description", "what_happened", "witnesses"]


def _confidence_decimal(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError("confidence must be a number")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise ValueError("confidence must be a finite number") from None


Confidence = Annotated[
    Decimal,
    BeforeValidator(_confidence_decimal),
    Field(ge=Decimal("0"), le=Decimal("1"), max_digits=3, decimal_places=2),
]


def sanitize_summary_en(value: str) -> str:
    """Redact identifier-shaped content, reject phone/email hits, and normalize spacing."""
    if not isinstance(value, str) or not 1 <= len(value) <= 600:
        raise ValueError("summary must contain 1 to 600 characters")

    result = redact(value)
    if any(item.type in {"PHONE", "EMAIL"} for item in result.replacements):
        raise ValueError("summary contains a phone or email pattern")

    summary = " ".join(result.text.split())
    if not 1 <= len(summary) <= 600:
        raise ValueError("summary must contain 1 to 600 characters")
    return summary


class IncidentAnalysisOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)

    incident_type: IncidentType
    severity: Severity
    confidence: Confidence
    red_flags: list[RedFlag]
    missing_details: list[MissingDetail]
    summary_en: str = Field(min_length=1, max_length=600)

    @field_validator("summary_en")
    @classmethod
    def sanitize_summary(cls, value: str) -> str:
        return sanitize_summary_en(value)
