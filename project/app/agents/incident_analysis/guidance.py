"""On-request reporter guidance computed strictly from persisted verified IDs."""

import json
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.legal_info.repository import LegalInfoRepository, LegalRepositoryError
from app.modules.legal_info.schemas import (
    LEGAL_NOTICE_EN,
    LEGAL_NOTICE_SI,
    LEGAL_NOTICE_TA,
    LegalNotice,
    LegalPassage,
)
from app.modules.legal_info.service import _chunk_citation_matches_source, _current_source, _row_source
from app.modules.reports.repository import ReportGuidanceInputs
from app.modules.support_resources.repository import (
    SupportResourceRepository,
    SupportResourceRepositoryError,
    is_currently_servable,
)
from app.modules.support_resources.schemas import (
    SupportLanguage,
    SupportResourceCard,
    SupportResourceRecord,
)

_LOCALIZED_NOTICE: dict[SupportLanguage, str] = {
    "si": LEGAL_NOTICE_SI,
    "ta": LEGAL_NOTICE_TA,
    "en": LEGAL_NOTICE_EN,
}


def resolve_guidance_language(language: str) -> SupportLanguage:
    if language in {"si", "ta", "en"}:
        return language
    if language == "si_en":
        return "si"
    if language == "ta_en":
        return "ta"
    return "en"


class ReportGuidanceResponse(BaseModel):
    """Reporter-safe guidance computed on request; never includes raw report text."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "pending", "unavailable"]
    language: SupportLanguage
    resources: list[SupportResourceCard] = Field(default_factory=list, max_length=60)
    legal_passages: list[LegalPassage] = Field(default_factory=list, max_length=10)
    notice: LegalNotice
    localized_notice: str = Field(min_length=1, max_length=100)


class ReportGuidanceService:
    def __init__(
        self,
        support_repository: SupportResourceRepository,
        legal_repository: LegalInfoRepository,
        *,
        clock=None,
    ):
        self._support_repository = support_repository
        self._legal_repository = legal_repository
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    def build_guidance(self, inputs: ReportGuidanceInputs) -> ReportGuidanceResponse:
        language = resolve_guidance_language(inputs.language)
        notice = LegalNotice(si=LEGAL_NOTICE_SI, ta=LEGAL_NOTICE_TA, en=LEGAL_NOTICE_EN)
        localized_notice = _LOCALIZED_NOTICE[language]

        if inputs.analysis_state == "pending":
            return ReportGuidanceResponse(
                status="pending",
                language=language,
                resources=[],
                legal_passages=[],
                notice=notice,
                localized_notice=localized_notice,
            )

        now = self._clock()
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)

        resources = self._load_resources(inputs.referral_resource_ids, language, now)
        passages = self._load_legal_passages(inputs.legal_source_ids, language, now)

        status: Literal["ready", "pending", "unavailable"] = (
            "ready" if (resources or passages) else "unavailable"
        )
        return ReportGuidanceResponse(
            status=status,
            language=language,
            resources=resources,
            legal_passages=passages,
            notice=notice,
            localized_notice=localized_notice,
        )

    def _load_resources(
        self,
        resource_ids: list[str],
        language: SupportLanguage,
        now: datetime,
    ) -> list[SupportResourceCard]:
        if not resource_ids:
            return []
        try:
            rows = self._support_repository.find_verified_by_ids(resource_ids=resource_ids)
        except SupportResourceRepositoryError:
            return []
        cards: list[SupportResourceCard] = []
        for row in rows:
            try:
                record = SupportResourceRecord.model_validate_json(
                    json.dumps(row, ensure_ascii=False),
                )
            except (ValidationError, TypeError, ValueError):
                continue
            if not is_currently_servable(record, now=now):
                continue
            display_language: SupportLanguage = (
                language if language in record.languages_supported else "en"
            )
            display_name = getattr(record, f"name_{display_language}")
            cards.append(SupportResourceCard(
                resource_id=record.resource_id,
                category=record.category,
                display_name=display_name,
                display_language=display_language,
                contact_details=record.contact_details,
                hours=record.hours,
                hours_language=record.hours_language,
                source_url=record.source_url,
            ))
        return cards

    def _load_legal_passages(
        self,
        source_ids: list[str],
        language: SupportLanguage,
        now: datetime,
    ) -> list[LegalPassage]:
        if not source_ids:
            return []
        try:
            rows = self._legal_repository.find_verified_by_source_ids(
                source_ids=source_ids,
                language=language,
            )
        except LegalRepositoryError:
            return []
        passages: list[LegalPassage] = []
        seen_sources: set[str] = set()
        for row in rows:
            try:
                source = _row_source(row)
            except (ValidationError, TypeError, ValueError):
                continue
            if (
                source.jurisdiction != "LK"
                or source.language != language
                or not _current_source(source, now)
                or not _chunk_citation_matches_source(row, source)
                or source.source_id in seen_sources
            ):
                continue
            text = row.get("passage")
            provision = row.get("provision_citation")
            if (
                not isinstance(text, str)
                or not 1 <= len(text) <= 1000
                or not isinstance(provision, str)
                or not provision.strip()
                or len(str(row.get("source_citation", ""))) + len(provision.strip()) + 2 > 700
            ):
                continue
            passages.append(LegalPassage(
                source_id=source.source_id,
                chunk_id=str(row.get("chunk_id", "")),
                title=str(row["source_title"]),
                citation=f"{row['source_citation']}, {provision.strip()}",
                source_url=str(row["source_url"]),
                language=row["language"],
                version=str(row["source_version"]),
                verified_at=str(row["source_verified_at"]),
                passage=text,
                relevance_score=1.0,
            ))
            seen_sources.add(source.source_id)
        return passages


def build_guidance_service() -> ReportGuidanceService:
    return ReportGuidanceService(SupportResourceRepository(), LegalInfoRepository())
