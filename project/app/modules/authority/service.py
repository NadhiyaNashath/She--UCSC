"""Owner C: fictional results scoped by query; real jurisdiction policy is pending."""

from app.modules.authority.schemas import (
    ActionRequest, ActionsResponse, AuthorityAction, AuthorityHotspot,
    AuthorityHotspotsResponse, CaseSummary, CasesResponse,
)


def cases(country: str, region: str) -> CasesResponse:
    return CasesResponse(cases=[CaseSummary(country=country, region=region)])


def case(case_id: str, country: str, region: str) -> CaseSummary:
    return CaseSummary(id=case_id, country=country, region=region)


def action(case_id: str, payload: ActionRequest) -> AuthorityAction:
    # Validate the reason at intake, but do not reflect potentially identifying text.
    return AuthorityAction(case_id=case_id, country=payload.country, region=payload.region)


def hotspots(country: str, region: str) -> AuthorityHotspotsResponse:
    return AuthorityHotspotsResponse(cells=[AuthorityHotspot(country=country, region=region)])


def actions(country: str, region: str) -> ActionsResponse:
    return ActionsResponse(actions=[AuthorityAction(country=country, region=region)])
