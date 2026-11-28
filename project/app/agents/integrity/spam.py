"""Deterministic spam-pattern signals, never a judgement about a reporter."""

import re
from collections import Counter
from datetime import UTC, timedelta
from typing import Literal

from pydantic import Field

from app.agents.integrity.duplicates import (
    MAX_CANDIDATES, DuplicateContext, DuplicateModel, DuplicateReport,
    normalize_report_text, report_key,
)

SpamSignal = Literal[
    "repeated_characters", "repeated_words", "repeated_passages",
    "excessive_links", "similar_report_burst",
]
_PLACEHOLDER = re.compile(r"\[[A-Z][A-Z0-9_]*\]", re.IGNORECASE)
_URL = re.compile(r"(?<![\w@])(?:https?://|www\.)[^\s<>\[\]]+", re.IGNORECASE)


class SpamPolicy(DuplicateModel):
    """Adjustable review thresholds, not calibrated fraud probabilities."""

    repeated_character_count: int = Field(default=12, ge=8, le=1000, strict=True)
    repeated_character_group_size: int = Field(default=4, ge=3, le=100, strict=True)
    repeated_character_group_total: int = Field(default=24, ge=12, le=1000, strict=True)
    repeated_word_minimum: int = Field(default=20, ge=8, le=2000, strict=True)
    small_vocabulary_minimum: int = Field(default=8, ge=8, le=2000, strict=True)
    repetition_fraction: float = Field(default=0.8, gt=0.5, le=1, allow_inf_nan=False, strict=True)
    repeated_passage_minimum: int = Field(default=4, ge=3, le=100, strict=True)
    link_minimum: int = Field(default=5, ge=3, le=100, strict=True)
    burst_minimum: int = Field(default=5, ge=3, le=MAX_CANDIDATES + 1, strict=True)
    burst_window: timedelta = Field(default=timedelta(minutes=5), gt=timedelta(0),
                                    le=timedelta(hours=24), strict=True)


class SpamCheckResult(DuplicateModel):
    status: Literal["checked", "partial", "not_checked", "insufficient_text", "unavailable"]
    signals: tuple[SpamSignal, ...] = ()
    link_count: int = Field(default=0, ge=0)
    burst_report_count: int = Field(default=0, ge=0, le=MAX_CANDIDATES + 1)
    burst_status: Literal["checked", "partial", "not_checked"] = "not_checked"
    candidates_truncated: bool = False

    @property
    def possible_spam(self) -> bool:
        return bool(self.signals)


def _repeated_passage(words: list[str], policy: SpamPolicy) -> bool:
    # Compare consecutive blocks of 4–12 words. Most of the report must consist
    # of repeated blocks; quoting or repeating a short phrase is not enough.
    for width in range(4, min(12, len(words) // policy.repeated_passage_minimum) + 1):
        for offset in range(width):
            previous = None
            repetitions = 0
            for index in range(offset, len(words) - width + 1, width):
                block = tuple(words[index:index + width])
                # A block made from one repeated word belongs to the separate
                # word threshold, not a lower-threshold passage signal.
                if len(set(block)) < 2:
                    previous = None
                    repetitions = 0
                    continue
                repetitions = repetitions + 1 if block == previous else 1
                previous = block
                if (repetitions >= policy.repeated_passage_minimum
                        and repetitions * width >= policy.repetition_fraction * len(words)):
                    return True
    return False


def _same_known_area(current: DuplicateReport, previous: DuplicateReport) -> bool | None:
    if current.grid_id is not None and previous.grid_id is not None:
        return current.grid_id == previous.grid_id
    if current.district_id is not None and previous.district_id is not None:
        return current.district_id == previous.district_id
    return None


def _burst(context: DuplicateContext, text: str, policy: SpamPolicy):
    current = context.current
    # Submission time, not incident time, defines a submission burst. A known
    # comparable coarse area is required; no raw GPS or account data is used.
    if current.received_at is None or (current.grid_id is None and current.district_id is None):
        return 0, "not_checked"
    count = 1
    incomplete = context.candidates_truncated
    seen = {report_key(current.id)}
    instant = current.received_at.astimezone(UTC)
    for previous in context.previous_reports:
        key = report_key(previous.id)
        if key in seen or previous.withdrawn:
            continue
        if (previous.country, previous.region) != (current.country, current.region):
            continue
        seen.add(key)
        if normalize_report_text(previous.redacted_text) != text:
            continue
        if previous.received_at is None:
            incomplete = True
            continue
        age = instant - previous.received_at.astimezone(UTC)
        if age < timedelta(0) or age > policy.burst_window:
            continue
        same_area = _same_known_area(current, previous)
        if same_area is None:
            incomplete = True
        elif same_area:
            count += 1
    return count, "partial" if incomplete else "checked"


def check_spam_patterns(context: DuplicateContext, *, policy: SpamPolicy | None = None) -> SpamCheckResult:
    """Return structural review signals without exposing text, URLs or identities."""
    context = DuplicateContext.model_validate(context.model_dump(warnings=False))
    policy = SpamPolicy() if policy is None else SpamPolicy.model_validate(policy.model_dump(warnings=False))
    if context.current.withdrawn:
        return SpamCheckResult(status="not_checked")
    text = normalize_report_text(context.current.redacted_text)
    content = _PLACEHOLDER.sub("", text)
    if not any(character.isalnum() for character in content):
        return SpamCheckResult(status="insufficient_text")

    signals: list[SpamSignal] = []
    repeated_character = re.compile(r"([^\W_])\1{" + str(policy.repeated_character_count - 1) + r",}")
    groups = re.compile(r"([^\W_])\1{" + str(policy.repeated_character_group_size - 1) + r",}")
    grouped_count = sum(len(match[0]) for match in groups.finditer(content))
    alphanumeric_count = sum(character.isalnum() for character in content)
    if (repeated_character.search(content) or
            grouped_count >= policy.repeated_character_group_total
            and grouped_count >= policy.repetition_fraction * alphanumeric_count):
        signals.append("repeated_characters")
    words = [word.strip('.,!?;:()"\u2026\u2014-') for word in content.split()]
    words = [word for word in words if any(character.isalnum() for character in word)]
    common = Counter(words).most_common(2)
    most_common_count = common[0][1] if common else 0
    # Two heavily repeated words can dominate a short report without either
    # word reaching 80% alone. Do not lower the existing single-word threshold.
    small_vocabulary = (len(words) >= policy.small_vocabulary_minimum and len(common) == 2
        and common[1][1] >= 3 and sum(count for _, count in common) >= policy.repetition_fraction * len(words))
    if (len(words) >= policy.repeated_word_minimum and most_common_count >= policy.repetition_fraction * len(words)
            or small_vocabulary):
        signals.append("repeated_words")
    elif _repeated_passage(words, policy):
        signals.append("repeated_passages")
    link_count = sum(1 for _ in _URL.finditer(content))
    if link_count >= policy.link_minimum:
        signals.append("excessive_links")

    burst_count, burst_status = _burst(context, text, policy)
    if burst_count >= policy.burst_minimum:
        signals.append("similar_report_burst")
    return SpamCheckResult(status="checked" if burst_status == "checked" else "partial",
        signals=tuple(signals), link_count=link_count, burst_report_count=burst_count,
        burst_status=burst_status, candidates_truncated=context.candidates_truncated)
