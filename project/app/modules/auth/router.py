"""Thin auth routes; signup validation never reflects sensitive input."""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute

from app.core.auth import CurrentUser, get_current_user
from app.core.db import SupabaseNotConfiguredError, get_admin_client
from app.modules.auth import service
from app.modules.auth.schemas import ELIGIBILITY_ERROR, MeResponse, SignupRequest, SignupResponse

logger = logging.getLogger("safestep.auth")


class PrivateInputRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def private_handler(request: Request):
            # Explicitly excluded from body logging/tracing. No body is copied to state.
            request.state.exclude_body_logging = True
            try:
                return await handler(request)
            except RequestValidationError:
                # FastAPI's default errors include input, including entire bodies.
                raise HTTPException(422, ELIGIBILITY_ERROR) from None

        return private_handler


router = APIRouter(prefix="/auth", tags=["auth"], route_class=PrivateInputRoute)


def admin_client():
    try:
        return get_admin_client()
    except SupabaseNotConfiguredError:
        logger.warning("supabase_not_configured")
        raise HTTPException(503, "Authentication service unavailable") from None
    except Exception:
        # Fixed codes only: no exception text, tracebacks or configuration values.
        logger.warning("supabase_client_initialization_failed")
        raise HTTPException(503, "Authentication service unavailable") from None


def signup_client(request: Request, client=Depends(admin_client)):
    service.check_signup_rate_limit(client, request.client.host if request.client else "unknown")
    return client


@router.post("/signup", status_code=201, response_model=SignupResponse)
def signup(data: SignupRequest, client=Depends(signup_client)) -> SignupResponse:
    return service.signup(data, client)


@router.get("/me", response_model=MeResponse)
def me(user: Annotated[CurrentUser, Depends(get_current_user)], client=Depends(admin_client)) -> MeResponse:
    return service.get_profile(user, client)
