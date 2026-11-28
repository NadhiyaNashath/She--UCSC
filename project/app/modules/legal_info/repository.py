"""Read-only service-role access to verified legal source chunks."""

from datetime import datetime, timezone
from typing import Any

from app.core.db import get_admin_client
from app.modules.legal_info.schemas import LegalCategory, LegalLanguage

_CHUNK_COLUMNS = (
    "chunk_id,source_id,source_title,source_citation,source_url,language,source_version,"
    "source_version_date,source_verified_at,provision_citation,passage,legal_categories,"
    "incident_types,red_flags,subjects,legal_sources!inner("
    "source_id,title,jurisdiction,citation,source_url,language,version,version_date,"
    "retrieved_at,verified_by,verified_at,reverify_by,active,legal_categories,"
    "incident_types,red_flags,subjects,authority_types)"
)


class LegalRepositoryError(RuntimeError):
    """Fixed lookup failure; never retains database responses or identifiers."""

    def __init__(self):
        super().__init__("LEGAL_INFO_LOOKUP_FAILED")


class LegalInfoRepository:
    def __init__(self, *, client=None, clock=None):
        self._client = client
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def _db(self):
        if self._client is None:
            try:
                self._client = get_admin_client(postgrest_client_timeout=1.5)
            except Exception:
                raise LegalRepositoryError() from None
        return self._client

    def find_candidates(
        self,
        *,
        categories: list[LegalCategory],
        language: LegalLanguage,
    ) -> list[dict[str, Any]]:
        if not categories or len(set(categories)) != len(categories):
            raise LegalRepositoryError()
        now = self._clock()
        if now.tzinfo is None:
            raise LegalRepositoryError()
        try:
            response = (
                self._db()
                .table("legal_source_chunks")
                .select(_CHUNK_COLUMNS)
                .overlaps("legal_categories", categories)
                .eq("legal_sources.jurisdiction", "LK")
                .eq("legal_sources.language", language)
                .eq("legal_sources.active", True)
                .lte("legal_sources.verified_at", now.isoformat())
                .gt("legal_sources.reverify_by", now.isoformat())
                .limit(100)
                .execute()
            )
            if not isinstance(response.data, list):
                raise ValueError
            return response.data
        except Exception:
            raise LegalRepositoryError() from None

    def find_verified_by_source_ids(
        self,
        *,
        source_ids: list[str],
        language: LegalLanguage,
    ) -> list[dict[str, Any]]:
        """Read-only lookup of active, verified legal chunks by source ID and language."""
        if not source_ids:
            return []
        now = self._clock()
        if now.tzinfo is None:
            raise LegalRepositoryError()
        try:
            response = (
                self._db()
                .table("legal_source_chunks")
                .select(_CHUNK_COLUMNS)
                .in_("source_id", list(dict.fromkeys(source_ids)))
                .eq("legal_sources.jurisdiction", "LK")
                .eq("legal_sources.language", language)
                .eq("legal_sources.active", True)
                .lte("legal_sources.verified_at", now.isoformat())
                .gt("legal_sources.reverify_by", now.isoformat())
                .limit(30)
                .execute()
            )
            if not isinstance(response.data, list):
                raise ValueError
            return response.data
        except Exception:
            raise LegalRepositoryError() from None
