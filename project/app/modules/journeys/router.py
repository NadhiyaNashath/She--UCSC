"""Owner A: journey, place, route, and public sharing stub endpoints."""

from fastapi import APIRouter

from app.modules.journeys import service
from app.modules.journeys.schemas import (
    JourneyResponse, LocationRequest, RoutesRequest, RoutesResponse, SearchPlacesRequest,
    SearchPlacesResponse, ShareSessionRequest, ShareSessionResponse,
    StartJourneyRequest, TrackingResponse,
)

router = APIRouter(tags=["journeys"])


@router.post("/journeys/search-places", response_model=SearchPlacesResponse)
def search_places(payload: SearchPlacesRequest) -> SearchPlacesResponse:
    return service.search_places(payload)


@router.post("/journeys/routes", response_model=RoutesResponse)
def routes(payload: RoutesRequest) -> RoutesResponse:
    return service.routes(payload)


@router.post("/journeys/start", response_model=JourneyResponse)
def start(payload: StartJourneyRequest) -> JourneyResponse:
    return service.start(payload)


@router.post("/journeys/{id}/location", response_model=JourneyResponse)
def location(id: str, payload: LocationRequest) -> JourneyResponse:
    return service.location(id, payload)


@router.post("/journeys/{id}/stop", response_model=JourneyResponse)
def stop(id: str) -> JourneyResponse:
    return service.stop(id)


@router.post("/share-sessions", response_model=ShareSessionResponse)
def share(payload: ShareSessionRequest) -> ShareSessionResponse:
    return service.share(payload)


@router.get("/track/{token}", response_model=TrackingResponse)
def track(token: str) -> TrackingResponse:
    return service.track(token)
