"""Deterministic possible-duplicate checks on identity-free report snapshots."""

import re
import unicodedata
from datetime import UTC, date, timedelta
from math import ceil
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.agents.integrity.missing_information import ReportInformation

MAX_CANDIDATES = 500
DEFAULT_TIME_WINDOW = timedelta(hours=24)
_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z0-9_]*\]", re.IGNORECASE)


class DuplicateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class DuplicateReport(DuplicateModel):
    """No identity, owner hashes, raw coordinates, or unredacted input belongs here."""

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    country: str = Field(pattern=r"^[a-z]{2}$")
    region: str = Field(min_length=1, max_length=64)
    redacted_text: str = Field(max_length=10_000, repr=False)
    received_at: AwareDatetime | None = None
    incident_at: AwareDatetime | None = None
    incident_date: date | None = None
    grid_id: str | None = Field(default=None, min_length=1, max_length=128)
    district_id: str | None = Field(default=None, min_length=1, max_length=64)
    withdrawn: bool = False


class DuplicateContext(DuplicateModel):
    current: DuplicateReport
    previous_reports: tuple[DuplicateReport, ...] = Field(default=(), max_length=MAX_CANDIDATES)
    candidates_truncated: bool = False
    current_information: ReportInformation | None = None


class DuplicateMatch(DuplicateModel):
    report_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    time_comparison: Literal["incident_time", "incident_date", "unavailable"]
    location_comparison: Literal["grid", "district", "unavailable"]


class DuplicateCheckResult(DuplicateModel):
    status: Literal["checked", "not_checked", "insufficient_text", "unavailable"]
    matches: tuple[DuplicateMatch, ...] = ()
    candidates_compared: int = Field(default=0, ge=0, le=MAX_CANDIDATES)
    candidates_truncated: bool = False

    @property
    def possible_duplicate(self) -> bool:
        return bool(self.matches)


def normalize_report_text(text: str) -> str:
    """Canonical Unicode, case folding and collapsed whitespace; punctuation is preserved."""
    if not isinstance(text, str) or len(text) > 10_000:
        raise ValueError("invalid_duplicate_text")
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def duplicate_match_key(text: str) -> str:
    """The normalized text with punctuation ignored, used only to match duplicates.

    Unicode punctuation (category P) becomes a space rather than being deleted,
    so "1.5" cannot merge into "15" and "bus-stop" matches "bus stop". Words are
    never changed, so negation still separates reports. Sinhala and Tamil vowel
    signs and joiners are marks and format characters, not punctuation, and are
    kept. normalize_report_text itself still preserves punctuation for spam.
    """
    normalized = normalize_report_text(text)
    return " ".join("".join(
        " " if unicodedata.category(character).startswith("P") else character
        for character in normalized
    ).split())


def report_key(report_id: str) -> str:
    try:
        return str(UUID(report_id))
    except ValueError:
        return report_id


def _time_comparison(current: DuplicateReport, previous: DuplicateReport, window: timedelta):
    if current.incident_at is not None and previous.incident_at is not None:
        difference = current.incident_at.astimezone(UTC) - previous.incident_at.astimezone(UTC)
        return abs(difference) <= window, "incident_time"
    current_date = current.incident_date or (current.incident_at.date() if current.incident_at else None)
    previous_date = previous.incident_date or (previous.incident_at.date() if previous.incident_at else None)
    if current_date is not None and previous_date is not None:
        # Dates alone do not establish an exact time; allow a neighbouring date
        # for reports around midnight, and disclose the lower precision.
        return abs((current_date - previous_date).days) <= ceil(window.total_seconds() / 86400), "incident_date"
    return True, "unavailable"


def _location_comparison(current: DuplicateReport, previous: DuplicateReport):
    if current.grid_id is not None and previous.grid_id is not None:
        return current.grid_id == previous.grid_id, "grid"
    if current.district_id is not None and previous.district_id is not None:
        return current.district_id == previous.district_id, "district"
    return True, "unavailable"


def find_possible_duplicates(
    context: DuplicateContext, *, time_window: timedelta = DEFAULT_TIME_WINDOW,
) -> DuplicateCheckResult:
    """Flag normalized matches (punctuation ignored); never reject, remove, or merge a report."""
    if not isinstance(time_window, timedelta) or time_window <= timedelta(0):
        raise ValueError("invalid_duplicate_time_window")
    context = DuplicateContext.model_validate(context.model_dump(warnings=False))
    current = context.current
    if current.withdrawn:
        return DuplicateCheckResult(status="not_checked")
    text = normalize_report_text(current.redacted_text)
    # Empty/punctuation-only or placeholder-only input carries no substantive
    # matching evidence. Numbered redaction placeholders do not identify people.
    if not any(character.isalnum() for character in _PLACEHOLDER.sub("", text)):
        return DuplicateCheckResult(status="insufficient_text")

    match_key = duplicate_match_key(current.redacted_text)
    matches = []
    compared = 0
    seen = {report_key(current.id)}
    for previous in context.previous_reports:
        key = report_key(previous.id)
        if key in seen or previous.withdrawn:
            continue
        if (previous.country, previous.region) != (current.country, current.region):
            continue
        if current.received_at and previous.received_at and previous.received_at > current.received_at:
            continue
        seen.add(key)
        close_time, time_method = _time_comparison(current, previous, time_window)
        close_location, location_method = _location_comparison(current, previous)
        if not close_time or not close_location:
            continue
        compared += 1
        if match_key == duplicate_match_key(previous.redacted_text):
            matches.append(DuplicateMatch(report_id=previous.id,
                time_comparison=time_method, location_comparison=location_method))
    return DuplicateCheckResult(status="checked", matches=tuple(matches), candidates_compared=compared,
                                candidates_truncated=context.candidates_truncated)
