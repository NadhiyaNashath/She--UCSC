"""SOS call targets plus the existing non-dispatching placeholder APIs."""

from typing import Annotated
from uuid import UUID
import secrets

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse
from fastapi.routing import APIRoute

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_public_rest_client, get_user_rest_client

from app.modules.sos import service
from app.modules.sos.schemas import (
    EmergencyNumbersResponse, LocationUpdate, NearbyPoliceResponse, SharedEmergencyLocation,
    SosCallTarget, SosEvent, TriggerRequest,
)

router = APIRouter(prefix="/sos", tags=["sos"])


class PrivateLocationRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def private_handler(request: Request):
            request.state.exclude_body_logging = True
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Check the location coordinates and accuracy.",
                                    headers=service.SHARE_HEADERS) from None
            except HTTPException as error:
                error.headers = {**(error.headers or {}), **service.SHARE_HEADERS}
                raise
            response.headers.update(service.SHARE_HEADERS)
            return response

        return private_handler


location_router = APIRouter(tags=["emergency location sharing"], route_class=PrivateLocationRoute)
User = Annotated[CurrentUser, Depends(get_current_user)]
UserClient = Annotated[httpx.AsyncClient, Depends(get_user_rest_client)]
PublicClient = Annotated[httpx.AsyncClient, Depends(get_public_rest_client)]


@location_router.post("/emergency-location-shares", response_model=SharedEmergencyLocation, status_code=201)
async def start_location_share(update: LocationUpdate, user: User, client: UserClient):
    return await service.start_location_share(client, user.id, update)


@location_router.get("/emergency-location-shares/{share_id}", response_model=SharedEmergencyLocation)
async def read_location_share(share_id: str, client: PublicClient):
    return await service.read_location_share(client, share_id)


@location_router.patch("/emergency-location-shares/{share_id}", response_model=SharedEmergencyLocation)
async def update_location_share(share_id: str, update: LocationUpdate, user: User, client: UserClient):
    return await service.update_location_share(client, user.id, share_id, update)


@location_router.delete("/emergency-location-shares/{share_id}", status_code=204)
async def end_location_share(share_id: str, user: User, client: UserClient):
    await service.end_location_share(client, share_id)
    return Response(status_code=204, headers=service.SHARE_HEADERS)


@location_router.get("/track/emergency/{share_id}", response_class=HTMLResponse, include_in_schema=False)
def emergency_tracking_page(share_id: str):
    service.validate_share_id(share_id)
    nonce = secrets.token_urlsafe(18)
    policy = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
              "connect-src 'self'; frame-src https://www.openstreetmap.org; "
              "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
    return HTMLResponse(service.tracking_page(nonce), headers={**service.SHARE_HEADERS,
        "Content-Security-Policy": policy, "X-Content-Type-Options": "nosniff"})


@router.get("/call-target/{contact_id}", response_model=SosCallTarget)
async def call_target(
    contact_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    client: Annotated[httpx.AsyncClient, Depends(get_user_rest_client)],
    response: Response,
) -> SosCallTarget:
    response.headers["Cache-Control"] = "no-store"
    return await service.get_call_target(client, user.id, contact_id)


@router.post("/trigger", response_model=SosEvent)
def trigger(payload: TriggerRequest) -> SosEvent:
    return service.trigger(payload)


@router.get("/nearby-police", response_model=NearbyPoliceResponse)
def nearby_police(
    country: Annotated[str, Query(pattern=r"^[a-z]{2}$")] = "lk",
    region: Annotated[str, Query(min_length=1)] = "stub-region",
) -> NearbyPoliceResponse:
    return service.nearby_police(country, region)


@router.get("/emergency-numbers", response_model=EmergencyNumbersResponse)
def emergency_numbers(country: str = "lk") -> EmergencyNumbersResponse:
    try:
        return service.emergency_numbers(country)
    except KeyError:
        raise HTTPException(status_code=404, detail="Country not configured") from None
