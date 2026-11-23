"""Owner C: authority-only stub endpoints and geographic query filters."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.auth import require_role
from app.modules.authority import service
from app.modules.authority.schemas import (
    ActionRequest, ActionsResponse, AuthorityAction, AuthorityHotspotsResponse, CaseSummary, CasesResponse,
)

CountryQuery = Annotated[str, Query(pattern=r"^[a-z]{2}$")]
RegionQuery = Annotated[str, Query(min_length=1)]
router = APIRouter(prefix="/authority", tags=["authority"], dependencies=[Depends(require_role("authority"))])


@router.get("/cases", response_model=CasesResponse)
def cases(country: CountryQuery = "lk", region: RegionQuery = "stub-region") -> CasesResponse:
    return service.cases(country, region)


@router.get("/cases/{id}", response_model=CaseSummary)
def case(id: str, country: CountryQuery = "lk", region: RegionQuery = "stub-region") -> CaseSummary:
    return service.case(id, country, region)


@router.post("/cases/{id}/actions", response_model=AuthorityAction)
def action(id: str, payload: ActionRequest) -> AuthorityAction:
    return service.action(id, payload)


@router.get("/hotspots", response_model=AuthorityHotspotsResponse)
def hotspots(country: CountryQuery = "lk", region: RegionQuery = "stub-region") -> AuthorityHotspotsResponse:
    return service.hotspots(country, region)


@router.get("/actions", response_model=ActionsResponse)
def actions(country: CountryQuery = "lk", region: RegionQuery = "stub-region") -> ActionsResponse:
    return service.actions(country, region)
