"""Authenticated add/list endpoints for the existing contact form."""

from collections.abc import AsyncIterator
from typing import Annotated
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials

from app.core.auth import CurrentUser, bearer, get_current_user, unauthorized
from app.core.config import Settings, get_settings
from app.modules.emergency_contacts.schemas import ContactInput, EmergencyContact
from app.modules.emergency_contacts.service import EmergencyContactService, UNAVAILABLE


class PrivateContactRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def private_handler(request: Request):
            request.state.exclude_body_logging = True
            try:
                response = await handler(request)
            except RequestValidationError:
                raise HTTPException(422, "Check the contact name and phone number.",
                                    headers={"Cache-Control": "no-store"}) from None
            except HTTPException as error:
                error.headers = {**(error.headers or {}), "Cache-Control": "no-store"}
                raise
            response.headers["Cache-Control"] = "no-store"
            return response

        return private_handler


router = APIRouter(prefix="/emergency-contacts", tags=["emergency contacts"],
                   route_class=PrivateContactRoute)


async def get_contact_service(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> AsyncIterator[EmergencyContactService]:
    # Contacts require a real bearer session, including in development.
    if credentials is None:
        raise unauthorized()
    origin = (settings.supabase_url or "").rstrip("/")
    key = settings.supabase_publishable_key
    try:
        parsed = urlsplit(origin)
        _ = parsed.port
        valid = (parsed.scheme == "https" and parsed.hostname
                 and not any((parsed.username, parsed.password, parsed.path,
                              parsed.query, parsed.fragment)))
    except ValueError:
        valid = False
    if not valid or key is None or not key.get_secret_value().strip():
        raise HTTPException(503, UNAVAILABLE)
    async with httpx.AsyncClient(
        base_url=f"{origin}/rest/v1/",
        headers={"apikey": key.get_secret_value(),
                 "Authorization": f"Bearer {credentials.credentials}"},
        timeout=10.0, trust_env=False, follow_redirects=False,
    ) as client:
        yield EmergencyContactService(client, user.id)


Service = Annotated[EmergencyContactService, Depends(get_contact_service)]


@router.get("", response_model=list[EmergencyContact], response_model_exclude_none=True)
async def list_contacts(service: Service):
    return await service.list()


@router.post("", status_code=201, response_model=EmergencyContact, response_model_exclude_none=True)
async def add_contact(request: ContactInput, service: Service):
    return await service.add(request)
