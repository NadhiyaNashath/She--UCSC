"""SOS contact-call preparation; event and police lookup remain placeholders."""

import re
import secrets
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.core.countries import get_country
from app.modules.sos.schemas import (
    EmergencyNumbersResponse, LocationUpdate, NearbyPoliceResponse, PoliceStation,
    SharedEmergencyLocation, SosCallTarget, SosEvent, TriggerRequest,
)

SHARE_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
SHARE_HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                 "X-Robots-Tag": "noindex, nofollow, noarchive"}
SHARE_UNAVAILABLE = "Location sharing is temporarily unavailable."
SHARE_ENDED = "Location share has ended or is unavailable."


def validate_share_id(share_id: str) -> None:
    if not SHARE_TOKEN.fullmatch(share_id):
        raise HTTPException(404, SHARE_ENDED, headers=SHARE_HEADERS)


async def _share_rpc(client: httpx.AsyncClient, operation: str, payload: dict) -> list[dict]:
    try:
        response = await client.post(f"rpc/{operation}_emergency_location_share", json=payload)
        response.raise_for_status()
        rows = response.json()
        if not response.is_success or not isinstance(rows, list) or len(rows) > 1:
            raise ValueError
        if rows and not isinstance(rows[0], dict):
            raise ValueError
        return rows
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(503, SHARE_UNAVAILABLE, headers=SHARE_HEADERS) from None


def _shared_location(rows: list[dict], owner: UUID | None, share_id: str | None) -> SharedEmergencyLocation:
    if not rows:
        raise HTTPException(404, SHARE_ENDED, headers=SHARE_HEADERS)
    try:
        row = rows[0]
        if owner is not None and UUID(row["user_id"]) != owner:
            raise ValueError
        if share_id is not None and row["share_id"] != share_id:
            raise ValueError
        view = SharedEmergencyLocation(
            share_id=row["share_id"], position={"latitude": row["latitude"], "longitude": row["longitude"]},
            accuracy_m=row["accuracy_m"], updated_at=row["updated_at"], expires_at=row["expires_at"],
        )
        view.updated_at = view.updated_at.astimezone(UTC)
        view.expires_at = view.expires_at.astimezone(UTC)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, SHARE_UNAVAILABLE, headers=SHARE_HEADERS) from None
    if view.expires_at <= datetime.now(UTC):
        raise HTTPException(404, SHARE_ENDED, headers=SHARE_HEADERS)
    return view


def _fix_payload(update: LocationUpdate) -> dict:
    return {"p_latitude": update.position.latitude, "p_longitude": update.position.longitude,
            "p_accuracy_m": update.accuracy_m}


async def start_location_share(client: httpx.AsyncClient, owner: UUID, update: LocationUpdate):
    rows = await _share_rpc(client, "start", {"p_share_id": secrets.token_urlsafe(32), **_fix_payload(update)})
    # The database may reuse the owner's active token; repeated starts do not extend expiry.
    if not rows:
        raise HTTPException(503, SHARE_UNAVAILABLE, headers=SHARE_HEADERS)
    return _shared_location(rows, owner, None)


async def read_location_share(client: httpx.AsyncClient, share_id: str):
    validate_share_id(share_id)
    rows = await _share_rpc(client, "read", {"p_share_id": share_id})
    return _shared_location(rows, None, share_id)


async def update_location_share(client: httpx.AsyncClient, owner: UUID, share_id: str, update: LocationUpdate):
    validate_share_id(share_id)
    rows = await _share_rpc(client, "update", {"p_share_id": share_id, **_fix_payload(update)})
    return _shared_location(rows, owner, share_id)


async def end_location_share(client: httpx.AsyncClient, share_id: str):
    validate_share_id(share_id)
    rows = await _share_rpc(client, "end", {"p_share_id": share_id})
    if not rows:
        raise HTTPException(404, SHARE_ENDED, headers=SHARE_HEADERS)
    if rows[0].get("share_id") != share_id:
        raise HTTPException(503, SHARE_UNAVAILABLE, headers=SHARE_HEADERS)


def tracking_page(nonce: str) -> str:
    return Path(__file__).with_name("tracking.html").read_text(encoding="utf-8").replace("__NONCE__", nonce)


async def get_call_target(client: httpx.AsyncClient, owner: UUID, contact_id: UUID) -> SosCallTarget:
    """Resolve only an owned saved contact, without storing an SOS event or location."""
    headers = {"Cache-Control": "no-store"}
    try:
        response = await client.get("emergency_contacts", params={
            "id": f"eq.{contact_id}", "user_id": f"eq.{owner}",
            "select": "id,user_id,name,phone", "limit": "1",
        })
        response.raise_for_status()
        rows = response.json()
        if not response.is_success or not isinstance(rows, list):
            raise ValueError
        if not rows:
            raise HTTPException(404, "Emergency contact not found.", headers=headers)
        if len(rows) != 1:
            raise ValueError
        row = rows[0]
        if UUID(row["user_id"]) != owner or UUID(row["id"]) != contact_id:
            raise ValueError
        return SosCallTarget(contact_id=row["id"], name=row["name"], phone=row["phone"])
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        raise HTTPException(503, "Emergency contact storage is unavailable.", headers=headers) from None


def trigger(payload: TriggerRequest) -> SosEvent:
    return SosEvent(country=payload.country, region=payload.region)


def nearby_police(country: str, region: str) -> NearbyPoliceResponse:
    return NearbyPoliceResponse(stations=[PoliceStation(country=country, region=region)])


def emergency_numbers(country: str) -> EmergencyNumbersResponse:
    config = get_country(country)
    return EmergencyNumbersResponse(country=config.code, emergency_numbers=config.emergency_numbers)
