"""Owner A: journey planner, live journey, location sharing and tracking endpoints.

Planner routes are public (no account is needed to plan). Live journeys and
share sessions require the signed-in traveller and are owner-only. The tracking
view is public to whoever holds the unguessable link, and to nobody else.
"""

from collections.abc import Callable
from typing import Annotated, TypeVar

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request, status
from fastapi.responses import HTMLResponse, Response

from app.core.auth import CurrentUser, get_current_user
from app.modules.journeys import service, tracking_page
from app.modules.journeys.schemas import (
    ArrivalRequest, JourneyConfigResponse, JourneyResponse, LocationRequest, RouteAdviceResponse, RoutesRequest, RoutesResponse,
    SearchPlacesRequest, SearchPlacesResponse, ShareSessionRequest, ShareSessionResponse, ShareStopResponse,
    StartJourneyRequest, TrackingResponse,
)
from app.modules.journeys.store import StoreUnavailable
from app.shared.schemas.hotspots import HotspotSource

router = APIRouter(tags=["journeys"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Id = Annotated[str, Path(min_length=1, max_length=64)]
Token = Annotated[str, Path(min_length=1, max_length=128)]
T = TypeVar("T")

# The contact's view must never be cached, forwarded with a referrer or indexed.
PRIVATE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                   "X-Robots-Tag": "noindex, nofollow"}


def _store_call(fn: Callable[..., T], *args: object) -> T:
    try:
        return fn(*args)
    except StoreUnavailable:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Journey service is unavailable") from None


def hotspot_source(request: Request) -> HotspotSource | None:
    """Injected at app start (main.py) so journeys never imports the hotspots module."""
    return getattr(request.app.state, "hotspot_source", None)


@router.get("/journeys/config", response_model=JourneyConfigResponse)
def journey_config(country: Annotated[str, Query(pattern=r"^[a-z]{2}$")] = "lk") -> JourneyConfigResponse:
    """Map bounds, centre, zoom and travel modes from the country record."""
    return service.journey_config(country)


@router.post("/journeys/search-places", response_model=SearchPlacesResponse)
async def search_places(payload: SearchPlacesRequest) -> SearchPlacesResponse:
    return await service.search_places(payload)


@router.post("/journeys/routes", response_model=RoutesResponse)
async def routes(payload: RoutesRequest, background_tasks: BackgroundTasks,
                 source: Annotated[HotspotSource | None, Depends(hotspot_source)]) -> RoutesResponse:
    return await service.plan_routes(payload, source, background_tasks)


@router.get("/journeys/routes/{case_id}/advice", response_model=RouteAdviceResponse)
def route_advice(case_id: Id) -> RouteAdviceResponse:
    return _store_call(service.route_advice, case_id)


@router.post("/journeys/start", response_model=JourneyResponse)
def start(payload: StartJourneyRequest, user: User) -> JourneyResponse:
    return _store_call(service.start, payload, user)


@router.post("/journeys/{id}/location", response_model=JourneyResponse)
def location(id: Id, payload: LocationRequest, user: User) -> JourneyResponse:
    return _store_call(service.location, id, payload, user)


@router.post("/journeys/{id}/arrival", response_model=JourneyResponse)
def arrival(id: Id, payload: ArrivalRequest, user: User) -> JourneyResponse:
    return _store_call(service.arrival, id, payload, user)


@router.post("/journeys/{id}/stop", response_model=JourneyResponse)
def stop(id: Id, user: User) -> JourneyResponse:
    return _store_call(service.stop, id, user)


@router.post("/share-sessions", response_model=ShareSessionResponse)
def share(payload: ShareSessionRequest, user: User, request: Request, response: Response) -> ShareSessionResponse:
    response.headers["Cache-Control"] = "no-store"
    return _store_call(service.create_share, payload, user, str(request.base_url))


@router.post("/share-sessions/{id}/stop", response_model=ShareStopResponse)
def stop_share(id: Id, user: User) -> ShareStopResponse:
    return _store_call(service.stop_share, id, user)


@router.get("/track/{token}", response_model=TrackingResponse)
def track(token: Token, response: Response) -> TrackingResponse:
    response.headers.update(PRIVATE_HEADERS)
    try:
        return _store_call(service.track, token)
    except HTTPException as error:
        error.headers = {**(error.headers or {}), **PRIVATE_HEADERS}
        raise


@router.get("/t/{token}", response_class=HTMLResponse, include_in_schema=False)
def tracking_view(token: Token) -> HTMLResponse:
    """The emergency contact's page. Static: it fetches /track/{token} itself."""
    html, csp = tracking_page.render()
    return HTMLResponse(html, headers={**PRIVATE_HEADERS, "Content-Security-Policy": csp,
                                       "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"})
