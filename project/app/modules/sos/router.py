"""SOS call targets plus the existing non-dispatching placeholder APIs."""

from typing import Annotated
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response

from app.core.auth import CurrentUser, get_current_user
from app.core.db import get_user_rest_client

from app.modules.sos import service
from app.modules.sos.schemas import EmergencyNumbersResponse, NearbyPoliceResponse, SosCallTarget, SosEvent, TriggerRequest

router = APIRouter(prefix="/sos", tags=["sos"])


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
