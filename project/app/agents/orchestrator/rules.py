"""Owner C: pure decision lookup, wording checks, and fixed retry limits."""

import re
from types import MappingProxyType
from typing import Literal, Mapping

from app.shared.schemas.common import Decision

Severity = Literal["unknown", "low", "medium", "high"]
EvidenceQuality = Literal["insufficient", "sufficient"]
MAX_AGENT_REVISIONS: int = 1
DECISION_TABLE: Mapping[str, Decision] = MappingProxyType({
    "high_severity": "escalate",
    "follow_up_needed": "ask_follow_up",
    "validated_evidence": "accept",
    "default": "hold",
})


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
