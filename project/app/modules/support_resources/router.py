"""Metadata-only readiness check for verified emergency support resources."""

import logging
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from app.modules.support_resources.repository import SupportResourceRepositoryError
from app.modules.support_resources.service import SupportResourceLookup
from app.modules.support_resources.repository import SupportResourceRepository

_LOG = logging.getLogger("safestep.support_resources")
router = APIRouter(tags=["support resources"])


class SupportResourceHealth(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "not_configured", "unavailable"]


def support_resources_health() -> SupportResourceHealth:
    try:
        status = SupportResourceLookup(
            SupportResourceRepository(),
        ).emergency_health_status()
    except SupportResourceRepositoryError:
        _LOG.warning("support_resources_health status=unavailable")
        return SupportResourceHealth(status="unavailable")
    if status == "not_configured":
        _LOG.warning("support_resources_health status=not_configured")
    return SupportResourceHealth(status=status)


@router.get("/health/support-resources", response_model=SupportResourceHealth)
def support_resources_health_route() -> SupportResourceHealth:
    return support_resources_health()
