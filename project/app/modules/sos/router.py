"""Owner B: SOS APIs; every action is explicitly a non-dispatching stub."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.modules.sos import service
from app.modules.sos.schemas import EmergencyNumbersResponse, NearbyPoliceResponse, SosEvent, TriggerRequest

router = APIRouter(prefix="/sos", tags=["sos"])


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
