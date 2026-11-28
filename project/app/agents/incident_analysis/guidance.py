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
from app.core.config import get_settings
from app.agents.incident_analysis.resource_lookup_mapping import resolve_lookup_language

_LOCALIZED_NOTICE: dict[SupportLanguage, str] = {
    "si": LEGAL_NOTICE_SI,
    "ta": LEGAL_NOTICE_TA,
    "en": LEGAL_NOTICE_EN,
}


def resolve_guidance_language(language: str) -> SupportLanguage:
    return resolve_lookup_language(language)


class ReportGuidanceResponse(BaseModel):
    """Reporter-safe guidance computed on request; never includes raw report text."""

    model_config = ConfigDict(extra="forbid", strict=True)

    status: Literal["ready", "pending", "unavailable", "lookup_failed"]
    reason_codes: list[Literal["support_lookup_failed", "legal_lookup_failed"]] = Field(
        default_factory=list,
        max_length=2,
    )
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
        resource_limit: int = 5,
        legal_passage_limit: int = 3,
    ):
        if type(resource_limit) is not int or not 1 <= resource_limit <= 60:
            raise ValueError("guidance_resource_limit_out_of_bounds")
        if type(legal_passage_limit) is not int or not 1 <= legal_passage_limit <= 10:
            raise ValueError("guidance_legal_passage_limit_out_of_bounds")
        self._support_repository = support_repository
        self._legal_repository = legal_repository
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._resource_limit = resource_limit
        self._legal_passage_limit = legal_passage_limit

    def build_guidance(self, inputs: ReportGuidanceInputs) -> ReportGuidanceResponse:
        language = resolve_guidance_language(inputs.language)
        notice = LegalNotice(si=LEGAL_NOTICE_SI, ta=LEGAL_NOTICE_TA, en=LEGAL_NOTICE_EN)
        localized_notice = _LOCALIZED_NOTICE[language]

        if inputs.incident_type == "garbage":
            return ReportGuidanceResponse(
                status="unavailable",
                language=language,
                resources=[],
                legal_passages=[],
                notice=notice,
                localized_notice=localized_notice,
            )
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

        resources, support_failed = self._load_resources(
            inputs.referral_resource_ids,
            language,
            now,
        )
        passages, legal_failed = self._load_legal_passages(
            inputs.legal_source_ids,
            language,
            now,
        )
        reason_codes = []
        if support_failed:
            reason_codes.append("support_lookup_failed")
        if legal_failed:
            reason_codes.append("legal_lookup_failed")

        status: Literal["ready", "pending", "unavailable", "lookup_failed"] = (
            "lookup_failed" if reason_codes
            else "ready" if (resources or passages)
            else "unavailable"
        )
        return ReportGuidanceResponse(
            status=status,
            reason_codes=reason_codes,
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
    ) -> tuple[list[SupportResourceCard], bool]:
        if not resource_ids:
            return [], False
        try:
            rows = self._support_repository.find_verified_by_ids(
                resource_ids=resource_ids[:self._resource_limit],
            )
        except SupportResourceRepositoryError:
            return [], True
        cards_by_id: dict[str, SupportResourceCard] = {}
        failed = False
        for row in rows:
            try:
                record = SupportResourceRecord.model_validate_json(
                    json.dumps(row, ensure_ascii=False),
                )
            except (ValidationError, TypeError, ValueError):
                failed = True
                continue
            if not is_currently_servable(record, now=now):
                continue
            display_language: SupportLanguage = (
                language if language in record.languages_supported else "en"
            )
            display_name = getattr(record, f"name_{display_language}")
            cards_by_id[str(record.resource_id)] = SupportResourceCard(
                resource_id=record.resource_id,
                category=record.category,
                display_name=display_name,
                display_language=display_language,
                contact_details=record.contact_details,
                hours=record.hours,
                hours_language=record.hours_language,
                source_url=record.source_url,
            )
        return [
            cards_by_id[resource_id]
            for resource_id in resource_ids[:self._resource_limit]
            if resource_id in cards_by_id
        ], failed

    def _load_legal_passages(
        self,
        source_ids: list[str],
        language: SupportLanguage,
        now: datetime,
    ) -> tuple[list[LegalPassage], bool]:
        if not source_ids:
            return [], False
        try:
            rows = self._legal_repository.find_verified_by_source_ids(
                source_ids=source_ids[:self._legal_passage_limit],
                language=language,
            )
        except LegalRepositoryError:
            return [], True
        passages_by_source: dict[str, LegalPassage] = {}
        seen_sources: set[str] = set()
        failed = False
        for row in rows:
            try:
                source = _row_source(row)
            except (ValidationError, TypeError, ValueError):
                failed = True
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
            passages_by_source[source.source_id] = LegalPassage(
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
                demo=(
                    "DEMO" in str(row["source_title"]).upper()
                    or "DEMO" in str(row["source_citation"]).upper()
                ),
            )
            seen_sources.add(source.source_id)
        passages = [
            passages_by_source[source_id]
            for source_id in source_ids[:self._legal_passage_limit]
            if source_id in passages_by_source
        ]
        return passages, failed


def build_guidance_service() -> ReportGuidanceService:
    settings = get_settings()
    return ReportGuidanceService(
        SupportResourceRepository(),
        LegalInfoRepository(),
        resource_limit=settings.report_guidance_resource_limit,
        legal_passage_limit=settings.report_guidance_legal_passage_limit,
    )
