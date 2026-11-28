"""Clean an in-memory copy and recheck supported patterns, without persistence."""

from typing import Literal

from pydantic import Field, StrictBool, model_validator

from app.agents.integrity.identifying_details import (
    IdentifyingDetailResult, IdentifierFinding, check_identifying_details,
)
from app.agents.integrity.missing_information import InformationModel
from app.modules.reports.service import redact

_CATEGORIES = {"PHONE": "phone_number", "EMAIL": "email_address", "ID": "nic_like_number"}


class RedactionRecheckResult(InformationModel):
    status: Literal["partial", "identifiers_remain", "insufficient_text", "not_checked", "unavailable"]
    # Even cleaned narratives may contain names/addresses. Suppress debug repr.
    cleaned_text: str | None = Field(default=None, max_length=10_000, repr=False)
    changed: StrictBool = False
    replacements: tuple[IdentifierFinding, ...] = ()
    recheck: IdentifyingDetailResult = Field(default_factory=lambda: IdentifyingDetailResult(status="not_checked"))
    privacy_cleared: Literal[False] = False
    persistence: Literal["in_memory_only"] = "in_memory_only"

    @model_validator(mode="after")
    def consistent_result(self):
        if self.status == "partial":
            if self.cleaned_text is None or self.recheck.status != "partial" or self.recheck.possible_identifying_details:
                raise ValueError("redaction_not_rechecked")
        elif self.cleaned_text is not None or self.changed:
            raise ValueError("unverified_cleaned_text")
        if self.status == "identifiers_remain" and not self.recheck.possible_identifying_details:
            raise ValueError("remaining_identifiers_not_detected")
        return self

    @property
    def supported_patterns_clear(self) -> bool:
        return self.status == "partial"


def redact_and_recheck(text: str) -> RedactionRecheckResult:
    """One redaction pass, one supported-pattern recheck, no automatic retries.

    Only a successful recheck returns a cleaned copy. Names, addresses and other
    unsupported identifiers remain unassessed; partial is not privacy clearance.
    The cleaned copy is explicit data, not suitable for messages/traces/logging.
    """
    if not isinstance(text, str) or len(text) > 10_000:
        return RedactionRecheckResult(status="unavailable")
    if not text.strip():
        return RedactionRecheckResult(status="insufficient_text")
    try:
        redacted = redact(text)
        if not isinstance(redacted.text, str) or not redacted.text.strip() or len(redacted.text) > 10_000:
            return RedactionRecheckResult(status="unavailable")
        counts = {}
        for replacement in redacted.replacements:
            category = _CATEGORIES[replacement.type]
            if type(replacement.count) is not int or not 1 <= replacement.count <= 10_000:
                raise ValueError("invalid_replacement_summary")
            counts[category] = counts.get(category, 0) + replacement.count
        replacements = tuple(IdentifierFinding(category=category, count=counts[category])
            for category in _CATEGORIES.values() if category in counts)
        recheck = check_identifying_details(redacted.text)
        recheck = IdentifyingDetailResult.model_validate(recheck.model_dump(warnings=False))
        if recheck.status != "partial":
            return RedactionRecheckResult(status="unavailable")
        if recheck.possible_identifying_details:
            return RedactionRecheckResult(status="identifiers_remain", replacements=replacements, recheck=recheck)
        return RedactionRecheckResult(status="partial", cleaned_text=redacted.text,
            changed=redacted.text != text, replacements=replacements, recheck=recheck)
    except Exception:
        # Provider/tool errors can include source text. Never return/log them.
        return RedactionRecheckResult(status="unavailable")
