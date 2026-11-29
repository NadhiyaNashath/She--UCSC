"""Owner C: authority console API. Officer role and verified jurisdiction only; see docs/authority-api.md.

List routes take only `limit` and `cursor` (reporting-contract section 21). Scope never comes from the
caller as a value: each officer's jurisdiction is read from storage inside every query. The whole-country,
read-only view is a fixed route (`/authority/all/...`), not a parameter, and still covers only the countries
in which the officer has a jurisdiction.
"""

from collections.abc import Callable
from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response

from app.core.auth import CurrentUser, require_role
from app.modules.authority import service
from app.modules.authority.repository import AuthorityError, AuthorityRepository
from app.modules.authority.schemas import (
    ActionRequest, ActionResult, ActionsResponse, AuthorityHotspotsResponse, CaseDetail, CasesResponse,
)
from app.shared.schemas.hotspots import HotspotSource

# Router-level role check too, so no future authority route can be added without it.
router = APIRouter(prefix="/authority", tags=["authority"], dependencies=[Depends(require_role("officer"))])
Officer = Annotated[CurrentUser, Depends(require_role("officer"))]
Limit = Annotated[int, Query(ge=1, le=service.MAX_PAGE, description="Page size")]
Cursor = Annotated[str | None, Query(min_length=1, max_length=service.MAX_CURSOR_LENGTH,
                                     description="Opaque `next_cursor` from the previous page")]
T = TypeVar("T")

# Fixed, content-free messages. Database text is never forwarded.
MESSAGES = {
    "no_jurisdiction": "No jurisdiction is assigned to this officer account",
    "outside_jurisdiction": "This case is outside your area. You can view it but not record actions on it",
    "role_not_permitted": "Role not permitted",
    "case_not_found": "Case not found",
    "case_closed": "This case already has a final decision",
    "idempotency_conflict": "This Idempotency-Key was already used for a different action",
    "invalid_input": "Invalid request",
    "unavailable": "Authority storage is temporarily unavailable",
    "identity_unavailable": "Reporter identity could not be loaded",
}
ERRORS = {status: {"description": text} for status, text in (
    (403, "Role not permitted, no jurisdiction, or a decision outside the officer's area"), (422, "Invalid request"), (503, "Storage unavailable"))}


def build_repository(user: CurrentUser) -> AuthorityRepository:
    return AuthorityRepository(user)


def hotspot_source(request: Request) -> HotspotSource | None:
    """The hotspots module's published areas, injected by main.py (the same source journeys uses)."""
    return getattr(request.app.state, "hotspot_source", None)


def _error(error: AuthorityError) -> HTTPException:
    return HTTPException(error.status_code, MESSAGES[error.code], headers={"Cache-Control": "no-store"})


def _run(response: Response, user: CurrentUser, action: Callable[[AuthorityRepository], T]) -> T:
    # Officer views change with consent and decisions; nothing may be cached by browsers or proxies.
    response.headers["Cache-Control"] = "no-store"
    try:
        return action(build_repository(user))
    except AuthorityError as error:
        raise _error(error) from None


@router.get("/cases", response_model=CasesResponse, responses=ERRORS)
def list_cases(response: Response, user: Officer, limit: Limit = service.DEFAULT_PAGE,
               cursor: Cursor = None) -> CasesResponse:
    """Escalated cases in the officer's jurisdiction, newest first. Withdrawn reports are excluded."""
    return _run(response, user, lambda repository: service.list_cases(repository, limit, cursor))


@router.get("/all/cases", response_model=CasesResponse, responses=ERRORS)
def list_all_cases(response: Response, user: Officer, limit: Limit = service.DEFAULT_PAGE,
                   cursor: Cursor = None) -> CasesResponse:
    """Read-only whole-country view: cases in every region of the officer's countries, newest first.
    `in_jurisdiction` is false for cases outside the officer's own regions; decisions on those are refused."""
    return _run(response, user, lambda repository: service.list_cases(repository, limit, cursor, everywhere=True))


@router.get("/cases/{case_id}", response_model=CaseDetail, responses={**ERRORS, 404: {"description": "Not found"}})
def get_case(case_id: UUID, response: Response, user: Officer) -> CaseDetail:
    """One case with its action history, from any region of the officer's countries. Reporter identity only in
    the officer's own regions and only while the reporter consents."""
    return _run(response, user, lambda repository: service.get_case(repository, case_id))


@router.post("/cases/{case_id}/actions", response_model=ActionResult, responses={
    **ERRORS, 404: {"description": "Not found"}, 409: {"description": "Case closed or key reused"}})
def record_action(
    case_id: UUID, payload: ActionRequest, response: Response, user: Officer,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key")],
) -> ActionResult:
    """Record confirm, dismiss or request_info with a reason. Repeating the same key replays the result."""
    try:
        key = UUID(idempotency_key)
        if str(key) != idempotency_key:
            raise ValueError
    except ValueError:
        raise HTTPException(422, MESSAGES["invalid_input"]) from None
    return _run(response, user, lambda repository: service.record_action(repository, case_id, payload, key))


@router.get("/hotspots", response_model=AuthorityHotspotsResponse, responses=ERRORS)
async def hotspots(response: Response, user: Officer,
                   source: Annotated[HotspotSource | None, Depends(hotspot_source)]) -> AuthorityHotspotsResponse:
    """Published hotspot areas and district-only totals in the officer's jurisdiction, each at least three."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await service.hotspots(build_repository(user), source)
    except AuthorityError as error:
        raise _error(error) from None


@router.get("/all/hotspots", response_model=AuthorityHotspotsResponse, responses=ERRORS)
async def all_hotspots(response: Response, user: Officer,
                       source: Annotated[HotspotSource | None, Depends(hotspot_source)]) -> AuthorityHotspotsResponse:
    """Read-only whole-country view of the published hotspot areas and district-only totals."""
    response.headers["Cache-Control"] = "no-store"
    try:
        return await service.hotspots(build_repository(user), source, everywhere=True)
    except AuthorityError as error:
        raise _error(error) from None


@router.get("/actions", response_model=ActionsResponse, responses=ERRORS)
def list_actions(response: Response, user: Officer, limit: Limit = service.DEFAULT_PAGE,
                 cursor: Cursor = None) -> ActionsResponse:
    """The action log for the officer's own regions, newest first. No edit or delete exists."""
    return _run(response, user, lambda repository: service.list_actions(repository, limit, cursor))
