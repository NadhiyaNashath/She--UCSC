"""Read-only service-role access to curated support-resource rows."""

from datetime import datetime, timezone
from typing import Any

from app.core.countries import get_country
from app.core.db import get_admin_client
from app.modules.support_resources.schemas import (
    SupportResourceCategory,
    SupportResourceRecord,
)

_RESOURCE_COLUMNS = (
    "resource_id,country,category,name_si,name_ta,name_en,contact_details,"
    "languages_supported,districts_served,hours,hours_language,source_url,"
    "verified_by,verified_at,reverify_by,active"
)


class SupportResourceRepositoryError(RuntimeError):
    """Fixed lookup failure; never retains database responses or identifiers."""

    def __init__(self):
        super().__init__("SUPPORT_RESOURCE_LOOKUP_FAILED")


class SupportResourceRepository:
    def __init__(self, *, client=None, clock=None):
        self._client = client
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _db(self):
        if self._client is None:
            try:
                self._client = get_admin_client(postgrest_client_timeout=1.5)
            except Exception:
                raise SupportResourceRepositoryError() from None
        return self._client

    @staticmethod
    def countrywide_districts() -> list[str]:
        try:
            return sorted(get_country("lk").districts)
        except Exception:
            raise SupportResourceRepositoryError() from None

    def find_verified(
        self,
        *,
        categories: list[SupportResourceCategory],
    ) -> list[dict[str, Any]]:
        if not categories or len(set(categories)) != len(categories):
            raise SupportResourceRepositoryError()
        now = self._clock()
        if now.tzinfo is None:
            raise SupportResourceRepositoryError()
        districts = self.countrywide_districts()
        try:
            response = (
                self._db()
                .table("support_resources")
                .select(_RESOURCE_COLUMNS)
                .eq("country", "lk")
                .in_("category", categories)
                .eq("active", True)
                .lte("verified_at", now.isoformat())
                .gt("reverify_by", now.isoformat())
                .contains("districts_served", districts)
                .execute()
            )
            if not isinstance(response.data, list):
                raise ValueError
            return response.data
        except Exception:
            raise SupportResourceRepositoryError() from None

    def get_countrywide_emergency_resources(self) -> list[dict[str, Any]]:
        """Used by the health check; returns rows only inside the backend."""
        return self.find_verified(categories=["helpline", "police", "medical"])

    def find_verified_by_ids(self, *, resource_ids: list[str]) -> list[dict[str, Any]]:
        """Read-only lookup of currently active, verified support resources by ID."""
        if not resource_ids:
            return []
        now = self._clock()
        if now.tzinfo is None:
            raise SupportResourceRepositoryError()
        try:
            response = (
                self._db()
                .table("support_resources")
                .select(_RESOURCE_COLUMNS)
                .eq("country", "lk")
                .in_("resource_id", list(dict.fromkeys(resource_ids)))
                .eq("active", True)
                .lte("verified_at", now.isoformat())
                .gt("reverify_by", now.isoformat())
                .limit(60)
                .execute()
            )
            if not isinstance(response.data, list):
                raise ValueError
            return response.data
        except Exception:
            raise SupportResourceRepositoryError() from None


def is_currently_servable(record: SupportResourceRecord, *, now: datetime) -> bool:
    return bool(
        record.active
        and record.verified_by.strip()
        and record.verified_at <= now
        and record.reverify_by > now
    )
