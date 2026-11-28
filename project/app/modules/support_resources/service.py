"""Deterministic, fail-closed support-resource lookup and card materialization."""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Literal
import json
from uuid import UUID

from pydantic import ValidationError

from app.agents.incident_analysis.tool_framework import AnalysisToolContext
from app.agents.incident_analysis.resource_lookup_mapping import (
    EMERGENCY_RESOURCE_CATEGORIES,
)
from app.modules.support_resources.repository import (
    SupportResourceRepository,
    SupportResourceRepositoryError,
    is_currently_servable,
)
from app.modules.support_resources.schemas import (
    SupportResourceArgs,
    SupportResourceCard,
    SupportResourceCategory,
    SupportResourceRecord,
    SupportResourceReference,
    SupportResourceToolResult,
)

_LOG = logging.getLogger("safestep.support_resources")
_LANGUAGE_FALLBACK: dict[str, tuple[str, ...]] = {
    "si": ("si", "en"),
    "ta": ("ta", "en"),
    "en": ("en",),
}
class SupportResourceLookup:
    def __init__(
        self,
        repository: SupportResourceRepository,
        *,
        clock=None,
    ):
        self._repository = repository
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._materialized_cards: dict[UUID, SupportResourceCard] = {}

    def lookup(
        self,
        category: SupportResourceCategory,
        context: AnalysisToolContext,
    ) -> tuple[SupportResourceToolResult, list[SupportResourceCard]]:
        try:
            parsed_args = SupportResourceArgs.model_validate({"category": category})
            if (
                context.lookup_policy is not None
                and parsed_args.category not in context.lookup_policy.support_categories
            ):
                return SupportResourceToolResult(status="no_result", resources=[]), []
            if context.country != "lk" or context.region_bucket != "countrywide":
                return SupportResourceToolResult(status="no_result", resources=[]), []
            if context.language not in _LANGUAGE_FALLBACK:
                return SupportResourceToolResult(status="no_result", resources=[]), []
            now = self._clock()
            rows = self._repository.find_verified(categories=[parsed_args.category])
            records = self._verified_countrywide_records(
                rows,
                category=parsed_args.category,
                now=now,
            )
            cards = self._rank_and_materialize(records, context.language)
            self._materialized_cards.update({
                card.resource_id: card for card in cards
            })
            references = [
                SupportResourceReference(resource_id=str(card.resource_id), category=card.category)
                for card in cards
            ]
            result = SupportResourceToolResult(
                status="found" if references else "no_result",
                resources=references,
            )
            return result, cards
        except (SupportResourceRepositoryError, ValidationError, TypeError, ValueError):
            raise
        except Exception:
            raise SupportResourceRepositoryError() from None

    def materialize_verified_cards(
        self,
        resource_ids: list[UUID],
        context: AnalysisToolContext,
    ) -> list[SupportResourceCard]:
        """Re-read fresh verified rows before any future reporter-facing response."""
        if not resource_ids or len(resource_ids) > 20 or len(set(resource_ids)) != len(resource_ids):
            return []
        if context.country != "lk" or context.region_bucket != "countrywide":
            return []
        if context.language not in _LANGUAGE_FALLBACK:
            return []
        now = self._clock()
        raw = self._repository.find_verified(categories=[
            category for category in (
                "counseling", "legal_aid", "shelter", "helpline",
                "police", "women_bureau", "medical",
            )
        ])
        records = self._verified_countrywide_records(raw, category=None, now=now)
        selected = [record for record in records if record.resource_id in set(resource_ids)]
        return self._rank_and_materialize(selected, context.language)

    def emergency_health_status(self) -> Literal["ready", "not_configured"]:
        rows = self._repository.get_countrywide_emergency_resources()
        records = self._verified_countrywide_records(rows, category=None, now=self._clock())
        return "ready" if records else "not_configured"

    def take_materialized_cards(
        self,
        resource_ids: list[str] | None = None,
    ) -> list[SupportResourceCard]:
        if resource_ids is None:
            selected = list(self._materialized_cards.values())
        else:
            ordered_ids = []
            for value in resource_ids:
                try:
                    resource_id = UUID(value)
                except (TypeError, ValueError):
                    continue
                if resource_id not in ordered_ids:
                    ordered_ids.append(resource_id)
            selected = [
                self._materialized_cards[resource_id]
                for resource_id in ordered_ids
                if resource_id in self._materialized_cards
            ]
            return selected
        selected.sort(key=lambda card: (card.category, str(card.resource_id)))
        return selected

    def _verified_countrywide_records(
        self,
        rows: list[dict],
        *,
        category: SupportResourceCategory | None,
        now: datetime,
    ) -> list[SupportResourceRecord]:
        district_ids = set(self._repository.countrywide_districts())
        records = []
        for row in rows:
            try:
                record = SupportResourceRecord.model_validate_json(
                    json.dumps(row, ensure_ascii=False),
                )
            except (ValidationError, TypeError, ValueError):
                continue
            if category is not None and record.category != category:
                continue
            if (
                record.country != "lk"
                or not is_currently_servable(record, now=now)
                or set(record.districts_served) != district_ids
            ):
                continue
            records.append(record)
        return records

    @staticmethod
    def _rank_and_materialize(
        records: list[SupportResourceRecord],
        language: Literal["si", "ta", "en"],
    ) -> list[SupportResourceCard]:
        ranked: list[tuple[int, int, int, str, SupportResourceCard]] = []
        for record in records:
            display_language = next(
                (
                    candidate for candidate in _LANGUAGE_FALLBACK[language]
                    if candidate in record.languages_supported
                ),
                None,
            )
            if display_language is None:
                continue
            display_name = getattr(record, f"name_{display_language}")
            language_rank = 2 if display_language == language else 1
            card = SupportResourceCard(
                resource_id=record.resource_id,
                category=record.category,
                display_name=display_name,
                display_language=display_language,
                contact_details=record.contact_details,
                hours=record.hours,
                hours_language=record.hours_language,
                source_url=record.source_url,
            )
            # Countrywide coverage is the only enabled region scope until the
            # checked-in district-to-region mapping receives explicit review.
            region_rank = 1
            category_rank = 1
            ranked.append((
                -region_rank, -language_rank, -category_rank,
                str(record.resource_id), card,
            ))
        ranked.sort(key=lambda item: item[:4])
        return [item[4] for item in ranked]

def support_resource_tool(lookup: SupportResourceLookup):
    """Build the framework tool definition without exposing card fields to the model."""
    from app.agents.incident_analysis.tool_framework import AnalysisToolDefinition
    from app.modules.support_resources.schemas import SupportResourceToolResult

    async def execute(args, context):
        if not isinstance(args, SupportResourceArgs):
            args = SupportResourceArgs.model_validate(args)
        result, _cards = await asyncio.to_thread(
            lookup.lookup,
            args.category,
            context,
        )
        return result

    def summarize(result: SupportResourceToolResult):
        return "found" if result.status == "found" else "no_result"

    return AnalysisToolDefinition(
        name="lookup_support_resources",
        description=(
            "Find verified support resources by category. Results expose resource IDs "
            "and categories only; contact details are never sent to the model."
        ),
        arguments_model=SupportResourceArgs,
        result_model=SupportResourceToolResult,
        timeout_seconds=1.5,
        feature_flag="report_tool_support_resources_enabled",
        execute=execute,
        summarize=summarize,
        requires_context=frozenset({"region_bucket"}),
    )

