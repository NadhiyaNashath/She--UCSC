"""Local checks for identifiers remaining in supposedly redacted report text.

Detection only: never rewrite a report, return matches, query identity records,
or call a model. Pattern checks are not a complete privacy clearance.
"""

from typing import Literal

from pydantic import Field, model_validator

from app.agents.integrity.duplicates import DuplicateModel
from app.modules.reports.service import redact

IdentifierCategory = Literal["phone_number", "email_address", "nic_like_number"]
UnassessedCategory = Literal["person_name", "street_address", "other_identifiers"]
_CATEGORIES: dict[str, IdentifierCategory] = {
    "PHONE": "phone_number", "EMAIL": "email_address", "ID": "nic_like_number",
}


class IdentifierFinding(DuplicateModel):
    category: IdentifierCategory
    count: int = Field(ge=1, le=10_000, strict=True)


class IdentifyingDetailResult(DuplicateModel):
    status: Literal["partial", "not_checked", "insufficient_text", "unavailable"]
    patterns_checked: bool = False
    findings: tuple[IdentifierFinding, ...] = ()
    unassessed_categories: tuple[UnassessedCategory, ...] = (
        "person_name", "street_address", "other_identifiers",
    )

    @model_validator(mode="after")
    def consistent_status(self):
        if self.status == "partial" and not self.patterns_checked:
            raise ValueError("identifier_patterns_not_checked")
        if self.status != "partial" and (self.patterns_checked or self.findings):
            raise ValueError("invalid_identifier_check_status")
        return self

    @property
    def possible_identifying_details(self) -> bool:
        return bool(self.findings)


def check_identifying_details(text: str) -> IdentifyingDetailResult:
    """Reuse the existing identifier tool, retaining only category/count summaries.

    It supports numeric Sri Lankan phones/NIC-like patterns, Sinhala/Tamil
    numerals, emails, and the redactor's supported English spoken-number forms.
    Existing replacement placeholders are not evidence of remaining identifiers.
    """
    if not isinstance(text, str) or len(text) > 10_000:
        return IdentifyingDetailResult(status="unavailable")
    if not text.strip():
        return IdentifyingDetailResult(status="insufficient_text")
    try:
        result = redact(text)
        counts: dict[str, int] = {}
        for replacement in result.replacements:
            category = _CATEGORIES[replacement.type]
            if type(replacement.count) is not int or replacement.count <= 0:
                raise ValueError("invalid_identifier_summary")
            counts[category] = counts.get(category, 0) + replacement.count
        findings = tuple(IdentifierFinding(category=category, count=counts[category])
                         for category in _CATEGORIES.values() if category in counts)
        # Deliberately discard the redactor's rewritten text. This checker must
        # neither expose detected values nor mutate the original report.
        return IdentifyingDetailResult(status="partial", patterns_checked=True, findings=findings)
    except Exception:
        # No exception messages, input values, snippets, positions or hashes are
        # copied into the result or logs, including failures in the reused tool.
        return IdentifyingDetailResult(status="unavailable")
