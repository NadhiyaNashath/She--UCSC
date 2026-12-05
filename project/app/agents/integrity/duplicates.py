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
NEAR_DUPLICATE_THRESHOLD = 0.8
MIN_NEAR_DUPLICATE_TOKENS = 5
_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z0-9_]*\]", re.IGNORECASE)
_NEGATION = frozenset({"no", "not", "never", "without", "cannot", "neither", "nor", "nothing", "nobody", "none"})


class DuplicateModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class DuplicateReport(DuplicateModel):
    """No identity, owner hashes, raw coordinates, or unredacted input belongs here."""

    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,128}$")
    country: str = Field(pattern=r"^[a-z]{2}$")
    region: str = Field(min_length=1, max_length=64)
    redacted_text: str = Field(max_length=10_000, repr=False)
    # PreparedText.english_text, already redacted and persisted on submission.
    # None preserves compatibility with older snapshots without translation.
    english_text: str | None = Field(default=None, max_length=10_000, repr=False)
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
    match_method: Literal["normalized", "token_overlap"] = "normalized"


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


def _substantive(text: str) -> bool:
    return any(character.isalnum() for character in _PLACEHOLDER.sub("", normalize_report_text(text)))


def _variants(report: DuplicateReport) -> tuple[str, ...]:
    # A translation cannot manufacture matching evidence for an empty source.
    if not _substantive(report.redacted_text):
        return ()
    return tuple(dict.fromkeys(text for text in (report.redacted_text, report.english_text)
                               if text is not None and _substantive(text)))


def _tokens(text: str) -> frozenset[str]:
    text = _PLACEHOLDER.sub("", normalize_report_text(text))
    text = re.sub(r"n['’]t\b", " not", text)
    return frozenset(duplicate_match_key(text).split())


def _near_match(left: frozenset[str], right: frozenset[str]) -> bool:
    """Jaccard word overlap; a conservative flag, not semantic equivalence."""
    if min(len(left), len(right)) < MIN_NEAR_DUPLICATE_TOKENS:
        return False
    if left & _NEGATION != right & _NEGATION:
        return False
    if {token for token in left if token.isdigit()} != {token for token in right if token.isdigit()}:
        return False
    return len(left & right) / len(left | right) >= NEAR_DUPLICATE_THRESHOLD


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
    """Compare source/English text; flag only, never reject, remove or merge.

    Exact normalized matching retains the existing disclosed unknown-context
    behavior. Token overlap >= 0.8 additionally requires known matching time
    and coarse area, at least five distinct tokens and no changed negation or
    numbers. Available translation quality limits cross-language coverage.
    """
    if not isinstance(time_window, timedelta) or time_window <= timedelta(0):
        raise ValueError("invalid_duplicate_time_window")
    context = DuplicateContext.model_validate(context.model_dump(warnings=False))
    current = context.current
    if current.withdrawn:
        return DuplicateCheckResult(status="not_checked")
    # Empty/punctuation-only or placeholder-only input carries no substantive
    # matching evidence. Numbered redaction placeholders do not identify people.
    if not _substantive(current.redacted_text):
        return DuplicateCheckResult(status="insufficient_text")

    variants = _variants(current)
    match_keys = {duplicate_match_key(text) for text in variants}
    token_sets = tuple(_tokens(text) for text in variants)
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
        previous_variants = _variants(previous)
        method = None
        if match_keys.intersection(duplicate_match_key(text) for text in previous_variants):
            method = "normalized"
        elif time_method != "unavailable" and location_method != "unavailable":
            if any(_near_match(left, _tokens(text)) for left in token_sets for text in previous_variants):
                method = "token_overlap"
        if method is not None:
            matches.append(DuplicateMatch(report_id=previous.id,
                time_comparison=time_method, location_comparison=location_method, match_method=method))
    return DuplicateCheckResult(status="checked", matches=tuple(matches), candidates_compared=compared,
                                candidates_truncated=context.candidates_truncated)
