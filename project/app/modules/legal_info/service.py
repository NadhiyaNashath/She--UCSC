"""Structured, citation-preserving retrieval over the curated legal corpus."""

import asyncio
from datetime import datetime, timezone
from typing import Any

from pydantic import ValidationError

from app.agents.incident_analysis.tool_framework import AnalysisToolContext
from app.modules.legal_info.repository import LegalInfoRepository, LegalRepositoryError
from app.modules.legal_info.schemas import (
    LEGAL_NOTICE_EN,
    LEGAL_NOTICE_SI,
    LEGAL_NOTICE_TA,
    LEGAL_RELEVANCE_THRESHOLD,
    LEGAL_RESULT_LIMIT,
    LegalAuthorityPointer,
    LegalAuthorityType,
    LegalCategory,
    LegalInfoArgs,
    LegalInfoModelResult,
    LegalInfoToolResult,
    LegalPassage,
    LegalSourceMetadata,
)

_INCIDENT_CATEGORIES: dict[str, tuple[LegalCategory, ...]] = {
    "verbal_harassment": ("harassment", "reporting_procedure"),
    "physical_harassment": ("harassment", "physical_violence", "reporting_procedure"),
    "stalking": ("harassment", "personal_safety", "reporting_procedure"),
    "indecent_exposure": ("harassment", "sexual_violence", "reporting_procedure"),
    "sexual_assault": ("sexual_violence", "physical_violence", "reporting_procedure"),
    "assault": ("physical_violence", "reporting_procedure"),
    "threat": ("threats", "personal_safety", "reporting_procedure"),
    "theft": ("property", "reporting_procedure"),
    "unsafe_environment": ("personal_safety", "reporting_procedure"),
    "other": ("reporting_procedure",),
    "unknown": ("reporting_procedure",),
}
_RED_FLAG_CATEGORIES: dict[str, tuple[LegalCategory, ...]] = {
    "sexual_violence": ("sexual_violence",),
    "weapon": ("weapon", "physical_violence"),
    "injury": ("injury", "physical_violence"),
    "threat_to_life": ("threats", "personal_safety"),
    "minor_involved": ("child_safety",),
    "repeated_offender": ("personal_safety",),
    "in_danger_now": ("personal_safety",),
}
_SUBJECT_CATEGORY: dict[str, LegalCategory] = {
    "me": "self_reporting",
    "someone_else": "third_party_reporting",
}
_SUPPORT_CATEGORY: dict[LegalAuthorityType, str] = {
    "police": "police",
    "women_bureau": "women_bureau",
    "legal_aid": "legal_aid",
}
_AUTHORITY_ORDER: tuple[LegalAuthorityType, ...] = ("police", "women_bureau", "legal_aid")


def build_legal_query(args: LegalInfoArgs) -> tuple[LegalCategory, ...]:
    """Map only validated enums to corpus tags; never accept narrative search text."""
    categories = list(_INCIDENT_CATEGORIES[args.incident_type])
    for flag in args.red_flags:
        categories.extend(_RED_FLAG_CATEGORIES[flag])
    categories.append(_SUBJECT_CATEGORY[args.subject])
    return tuple(dict.fromkeys(categories))


def _no_result(categories: tuple[LegalCategory, ...]) -> LegalInfoToolResult:
    return LegalInfoToolResult(
        status="no_relevant_source_found",
        mapped_categories=list(categories),
        passages=[],
        authorities=[],
        notice={
            "si": LEGAL_NOTICE_SI,
            "ta": LEGAL_NOTICE_TA,
            "en": LEGAL_NOTICE_EN,
        },
    )


def _current_source(metadata: LegalSourceMetadata, now: datetime) -> bool:
    verified = datetime.fromisoformat(metadata.verified_at.replace("Z", "+00:00"))
    reverify = datetime.fromisoformat(metadata.reverify_by.replace("Z", "+00:00"))
    return metadata.active and verified <= now < reverify


def _chunk_citation_matches_source(row: dict[str, Any], source: LegalSourceMetadata) -> bool:
    try:
        chunk_verified_at = datetime.fromisoformat(
            str(row["source_verified_at"]).replace("Z", "+00:00"),
        )
        source_verified_at = datetime.fromisoformat(
            source.verified_at.replace("Z", "+00:00"),
        )
        return (
            str(row.get("source_id")) == source.source_id
            and row.get("source_title") == source.title
            and row.get("source_citation") == source.citation
            and row.get("source_url") == source.source_url
            and row.get("language") == source.language
            and row.get("source_version") == source.version
            and str(row.get("source_version_date")) == source.version_date
            and chunk_verified_at == source_verified_at
            and set(row.get("legal_categories", [])) == set(source.legal_categories)
            and set(row.get("incident_types", [])) == set(source.incident_types)
            and set(row.get("red_flags", [])) == set(source.red_flags)
            and set(row.get("subjects", [])) == set(source.subjects)
        )
    except (KeyError, TypeError, ValueError):
        return False


def _row_source(row: dict[str, Any]) -> LegalSourceMetadata:
    nested = row.get("legal_sources")
    if isinstance(nested, list) and len(nested) == 1:
        nested = nested[0]
    if not isinstance(nested, dict):
        raise ValueError("legal_source_join_invalid")
    return LegalSourceMetadata.model_validate(nested)


def _score(args: LegalInfoArgs, source: LegalSourceMetadata) -> float:
    return (
        (0.5 if args.incident_type in source.incident_types else 0.0)
        + (0.25 if set(args.red_flags).intersection(source.red_flags) else 0.0)
        + (0.25 if args.subject in source.subjects else 0.0)
    )


class LegalInfoLookup:
    def __init__(
        self,
        repository: LegalInfoRepository,
        *,
        support_resource_lookup=None,
        clock=None,
    ):
        self._repository = repository
        self._support_resource_lookup = support_resource_lookup
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._materialized_results: list[LegalInfoToolResult] = []

    def lookup(
        self,
        args: LegalInfoArgs,
        context: AnalysisToolContext,
    ) -> LegalInfoToolResult:
        try:
            args = LegalInfoArgs.model_validate(args)
            categories = build_legal_query(args)
            if context.country != "lk" or context.language not in {"si", "ta", "en"}:
                return _no_result(categories)
            now = self._clock()
            if now.tzinfo is None:
                raise LegalRepositoryError()
            rows = self._repository.find_candidates(
                categories=list(categories),
                language=context.language,
            )
            candidates: list[tuple[float, LegalSourceMetadata, dict[str, Any]]] = []
            for row in rows:
                try:
                    source = _row_source(row)
                    score = _score(args, source)
                    if (
                        source.jurisdiction != "LK"
                        or source.language != context.language
                        or not _current_source(source, now)
                        or not _chunk_citation_matches_source(row, source)
                        or not set(categories).intersection(source.legal_categories)
                        or score < LEGAL_RELEVANCE_THRESHOLD
                    ):
                        continue
                    candidates.append((score, source, row))
                except (ValidationError, TypeError, ValueError):
                    continue
            candidates.sort(key=lambda item: (
                -item[0],
                item[1].title.casefold(),
                str(item[2].get("chunk_id", "")),
            ))
            selected = candidates[:LEGAL_RESULT_LIMIT]
            if not selected:
                return _no_result(categories)

            passages = []
            authority_types: set[LegalAuthorityType] = set()
            for score, source, row in selected:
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
                citation = f"{row['source_citation']}, {provision.strip()}"
                passages.append(LegalPassage(
                    source_id=source.source_id,
                    chunk_id=str(row.get("chunk_id", "")),
                    title=str(row["source_title"]),
                    citation=citation,
                    source_url=str(row["source_url"]),
                    language=row["language"],
                    version=str(row["source_version"]),
                    verified_at=str(row["source_verified_at"]),
                    passage=text,
                    relevance_score=score,
                    demo="DEMO" in str(row["source_title"]).upper() or "DEMO" in str(row["source_citation"]).upper(),
                ))
                authority_types.update(source.authority_types)
            if not passages:
                return _no_result(categories)
            authorities = self._authority_pointers(
                authority_types,
                context=context,
            )
            result = LegalInfoToolResult(
                status="found",
                mapped_categories=list(categories),
                passages=passages,
                authorities=authorities,
                notice={
                    "si": LEGAL_NOTICE_SI,
                    "ta": LEGAL_NOTICE_TA,
                    "en": LEGAL_NOTICE_EN,
                },
            )
            self._materialized_results.append(result)
            return result
        except (ValidationError, TypeError, ValueError):
            raise
        except LegalRepositoryError:
            raise
        except Exception:
            raise LegalRepositoryError() from None

    def model_reference(self, result: LegalInfoToolResult) -> LegalInfoModelResult:
        """Return IDs only; legal passages/citations stay outside the model context."""
        return LegalInfoModelResult(
            status=result.status,
            mapped_categories=result.mapped_categories,
            source_ids=[passage.source_id for passage in result.passages],
            authorities=result.authorities,
        )

    def take_materialized_results(self) -> list[LegalInfoToolResult]:
        results = self._materialized_results
        self._materialized_results = []
        return results

    def _authority_pointers(
        self,
        authority_types: set[LegalAuthorityType],
        *,
        context: AnalysisToolContext,
    ) -> list[LegalAuthorityPointer]:
        pointers = []
        for authority_type in _AUTHORITY_ORDER:
            if authority_type not in authority_types:
                continue
            resource_ids: list[str] = []
            if self._support_resource_lookup is not None:
                resource_result, _cards = self._support_resource_lookup.lookup(
                    _SUPPORT_CATEGORY[authority_type],
                    context,
                )
                resource_ids = [
                    item.resource_id for item in resource_result.resources
                ]
            pointers.append(LegalAuthorityPointer(
                authority_type=authority_type,
                support_resource_ids=resource_ids,
            ))
        return pointers


def legal_info_tool(lookup: LegalInfoLookup):
    """Build the tool registration; report text is not part of its executor input."""
    from app.agents.incident_analysis.tool_framework import AnalysisToolDefinition

    async def execute(args, context):
        if not isinstance(args, LegalInfoArgs):
            args = LegalInfoArgs.model_validate(args)
        result = await asyncio.to_thread(lookup.lookup, args, context)
        return lookup.model_reference(result)

    def summarize(result: LegalInfoModelResult):
        return "found" if result.status == "found" else "no_result"

    return AnalysisToolDefinition(
        name="lookup_legal_info",
        description=(
            "Find verified, exact legal-source passages using incident type, red flags, "
            "and subject enums. Never use report text as a query. Legal output is "
            "reference data, not legal advice."
        ),
        arguments_model=LegalInfoArgs,
        result_model=LegalInfoModelResult,
        timeout_seconds=1.5,
        feature_flag="report_tool_legal_info_enabled",
        execute=execute,
        summarize=summarize,
        allowed_argument_fields=frozenset({"subject"}),
    )
