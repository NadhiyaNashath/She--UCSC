"""Owner C: authority cases, actions, and aggregate jurisdiction contracts."""

from typing import Literal

from pydantic import Field, field_validator

from app.shared.schemas.common import CountryRegion, StubResponse


class CaseSummary(CountryRegion, StubResponse):
    id: str = "stub-case"
    status: Literal["stub_hold"] = "stub_hold"
    summary: str = "STUB: fictional redacted case."


class CasesResponse(StubResponse):
    cases: list[CaseSummary]


class ActionRequest(CountryRegion):
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("reason")
    @classmethod
    def require_reason(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("A non-blank reason is required")
        return value


class AuthorityAction(CountryRegion, StubResponse):
    id: str = "stub-action"
    case_id: str = "stub-case"
    reason: str = "STUB: fictional action reason; nothing logged to storage."


class ActionsResponse(StubResponse):
    actions: list[AuthorityAction]


class AuthorityHotspot(CountryRegion, StubResponse):
    cell_id: str = "stub-grid-cell"
    report_count: int = Field(default=3, ge=3)


class AuthorityHotspotsResponse(StubResponse):
    cells: list[AuthorityHotspot]
    message: str = "STUB: query filter only; verified jurisdiction enforcement is pending."
