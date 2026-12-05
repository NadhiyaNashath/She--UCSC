"""Owner C: pure decision lookup, wording checks, and fixed retry limits."""

import re
from types import MappingProxyType
from typing import Literal, Mapping

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.shared.schemas.common import Decision

Severity = Literal["unknown", "low", "medium", "high"]
EvidenceQuality = Literal["insufficient", "sufficient"]
MAX_AGENT_REVISIONS: int = 1
# Integrity reasons that send a report back to Incident Analysis for one re-run.
# HIGH_SEVERITY_WITH_MISSING_INFORMATION is deliberately absent: a re-run cannot add
# facts the report does not contain and must not lower severity, so that case ends
# with the follow-up flag and the officer case instead.
REANALYSIS_REASONS: tuple[str, ...] = (
    "ANALYSIS_REQUIRED_FIELDS_EMPTY",
    "ANALYSIS_OMITTED_MISSING_INFORMATION",
)
DECISION_TABLE: Mapping[str, Decision] = MappingProxyType({
    "high_severity": "escalate",
    "follow_up_needed": "ask_follow_up",
    "validated_evidence": "accept",
    "default": "hold",
})
SERIOUS_RED_FLAGS = frozenset({
    "sexual_violence",
    "weapon",
    "injury",
    "threat_to_life",
    "minor_involved",
    "in_danger_now",
})


def escalation_decision(
    analysis: IncidentAnalysisOutput,
) -> tuple[bool, Literal["high", "standard"] | None, str | None, Severity]:
    """Escalate from the final agent severity or an existing serious red flag."""
    final_severity = analysis.severity
    if SERIOUS_RED_FLAGS.intersection(analysis.red_flags):
        return True, "high", "red_flag", final_severity
    if final_severity == "high":
        return True, "high", "high_severity", final_severity
    return False, None, None, final_severity


def decide_report(
    severity: Severity, evidence_quality: EvidenceQuality,
    integrity_passed: bool, needs_follow_up: bool,
) -> Decision:
    """High severity wins; follow-up wins over acceptance; otherwise hold.

    Stub assessments remain insufficient. Accept requires sufficient evidence,
    a passed integrity audit, and a known severity; an LLM cannot override this.
    """
    if severity not in ("unknown", "low", "medium", "high"):
        raise ValueError("Unknown severity")
    if evidence_quality not in ("insufficient", "sufficient"):
        raise ValueError("Unknown evidence quality")
    if not isinstance(integrity_passed, bool) or not isinstance(needs_follow_up, bool):
        raise ValueError("Decision flags must be booleans")
    if severity == "high":
        return DECISION_TABLE["high_severity"]
    if needs_follow_up:
        return DECISION_TABLE["follow_up_needed"]
    if severity != "unknown" and evidence_quality == "sufficient" and integrity_passed:
        return DECISION_TABLE["validated_evidence"]
    return DECISION_TABLE["default"]


def can_revise(completed_revisions: int) -> bool:
    """One extra round at most; reject malformed counters."""
    if isinstance(completed_revisions, bool) or not isinstance(completed_revisions, int) or completed_revisions < 0:
        raise ValueError("Revision count must be a non-negative integer")
    return completed_revisions < MAX_AGENT_REVISIONS


def valid_route_wording(advice: str, language: str = "en") -> bool:
    """Require the exposure phrase and reject the forbidden assurance in code.

    Owner A: other languages use their approved phrase and forbidden terms from
    the shared locale files; English "safe" is rejected in every language.
    """
    if re.search(r"\bsafe\b", advice, re.IGNORECASE) is not None:
        return False
    if language == "en":
        return "lowest reported exposure" in advice.lower()
    from app.core.i18n import t

    terms = [term.strip() for term in t("safety_claim_terms", language).split(",") if term.strip()]
    return t("lowest_reported_exposure", language) in advice and not any(term in advice for term in terms)
