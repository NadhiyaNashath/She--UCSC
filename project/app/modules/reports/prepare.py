"""Synchronous prepare pipeline: raw content exists only before its first redactor.

This module is deliberately route-free. It has no logging and never serializes
input errors. The router converts fixed PrepareError codes into safe envelopes.
"""

import asyncio
from time import perf_counter
from dataclasses import dataclass
from typing import Callable
from uuid import UUID

from app.agents.incident_analysis.language_classifier import LanguageModel, classify_redacted_language
from app.agents.integrity.redaction import RedactionRecheckResult, redact_and_recheck
from app.agents.integrity.context import ContextAnalyzer, GroqContextAnalyzer, CONTEXT_TIMEOUT_SECONDS, with_explicit_time
from app.core.auth import CurrentUser
from app.core.config import Settings, get_settings
from app.core.countries import CountryRecord, get_country
from app.modules.reports.provider_tools import (
    GroqLanguageModel, GroqNameAddressRedactor, GroqTranslator, NameAddressRedactor,
    ProviderAdapterError, Translator,
)
from app.modules.reports.repository import ReportRepository, ReportRepositoryError, ReportingPolicy
from app.modules.reports.service import coarsen, redact
from app.shared.schemas.reporting import (
    CoarseLocation, DistrictLocation, PrepareReportRequest, PreparationResponse,
    PreparedText, ReportScope, TransientCoordinates,
    ReportContextAssessment,
)

PREPARE_DEADLINE_SECONDS = 30.0


class PrepareError(RuntimeError):
    """Fixed, content-free error code; safe for a route mapper only."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def reporting_policy(country: CountryRecord) -> ReportingPolicy:
    """Build trusted policy solely from checked-in country configuration."""
    if country.reporting is None:
        raise PrepareError("PRIVACY_CONFIGURATION_UNAVAILABLE")
    notices = frozenset(
        (country.code, version, locale)
        for version, locales in country.reporting.consent_notices.items()
        for locale in locales
    )
    return ReportingPolicy(
        scopes=frozenset((country.code, region) for region in country.reporting.regions),
        notices=notices,
        timezones=frozenset((country.code, zone) for zone in country.reporting.timezones),
    )


def _country_for_prepare(scope: ReportScope) -> CountryRecord:
    try:
        country = get_country(scope.country)
    except (KeyError, ValueError, OSError):
        raise PrepareError("PRIVACY_CONFIGURATION_UNAVAILABLE") from None
    if not country.permits_reporting_scope(scope.region):
        raise PrepareError("COUNTRY_OR_REGION_INVALID")
    return country


def _safe_location(location, *, region: str, country: CountryRecord):
    """Construct a fresh stored shape; never pass transient coordinates onward."""
    if location is None:
        return None
    if isinstance(location, DistrictLocation):
        try:
            matches_scope = country.district_region(location.district_id) == region
        except KeyError:
            matches_scope = False
        if not matches_scope:
            raise PrepareError("DISTRICT_INVALID")
        return DistrictLocation(kind="district", district_id=location.district_id)
    if not isinstance(location, TransientCoordinates):
        raise PrepareError("VALIDATION_FAILED")
    # This is the sole downstream use of the request's raw coordinate values.
    # coarsen has fixed non-value-bearing errors; the returned object has only a
    # grid cell and centre. Do not retain/pass the request location after this.
    try:
        latitude, longitude = coarsen(location.latitude, location.longitude)
    except ValueError:
        raise PrepareError("VALIDATION_FAILED") from None
    grid_id = _grid_id(latitude, longitude)
    return CoarseLocation(kind="coarse_point", grid_id=grid_id,
                          centroid_latitude=latitude, centroid_longitude=longitude, resolution_m=1000)


def _grid_id(latitude: float, longitude: float) -> str:
    """Stable opaque identifier for the reviewed coarse cell, never raw input."""
    # coarsen has already quantized to this point. Four-decimal centres are not
    # treated as original coordinates; the version prefix prevents silent grid changes.
    return f"spherical-bands-v1:{latitude:.4f}:{longitude:.4f}"


def _provider_error(error: ProviderAdapterError) -> PrepareError:
    if error.code == "PROCESSING_TIMEOUT":
        return PrepareError("PREPARE_TIMEOUT")
    if error.code == "PROCESSING_UNAVAILABLE":
        return PrepareError("PROCESSING_UNAVAILABLE")
    if error.code in {"TRANSLATION_FAILED", "TRANSLATION_INVALID", "TRANSLATION_TOO_LONG"}:
        return PrepareError(error.code)
    if error.code.startswith("NAME_REDACTION"):
        return PrepareError(error.code)
    return PrepareError("PROCESSING_UNAVAILABLE")


def _integrity_checked_text(text: str) -> str:
    """Only a rechecked copy may cross the preparation persistence boundary.

    This is the local supported-pattern check, not full privacy clearance. The
    existing name/address step remains required. No diagnostics/text are logged.
    """
    try:
        result = redact_and_recheck(text)
        result = RedactionRecheckResult.model_validate(result.model_dump(warnings=False))
        if result.status == "partial" and result.cleaned_text is not None and result.cleaned_text.strip():
            return result.cleaned_text
    except Exception:
        pass
    # Reuse the existing safe/retryable error contract without exposing input,
    # tool output, remaining identifier values or exception messages.
    raise PrepareError("PROCESSING_UNAVAILABLE") from None


@dataclass(slots=True)
class PrepareCoordinator:
    """Injected collaborators make the privacy sequence fully mockable."""

    repository: ReportRepository
    name_redactor: NameAddressRedactor
    translator: Translator
    language_model: LanguageModel | None
    country_loader: Callable[[ReportScope], CountryRecord] = _country_for_prepare
    context_analyzer: ContextAnalyzer | None = None

    async def prepare(self, payload: PrepareReportRequest) -> PreparationResponse:
        try:
            return await asyncio.wait_for(self._prepare(payload), timeout=PREPARE_DEADLINE_SECONDS)
        except TimeoutError:
            raise PrepareError("PREPARE_TIMEOUT") from None

    async def _prepare(self, payload: PrepareReportRequest) -> PreparationResponse:
        started = perf_counter()
        scope = ReportScope(country=payload.country, region=payload.region)
        draft_id, operation_id = payload.draft_id, payload.operation_id
        source_revision, input_method = payload.source_revision, payload.input_method
        transient_location = payload.location
        country = self.country_loader(scope)
        try:
            claim = await asyncio.to_thread(
                self.repository.accept_prepare_operation, scope, draft_id=draft_id,
                operation_id=operation_id, source_revision=source_revision,
            )
        except ReportRepositoryError as error:
            raise _repository_error(error) from None
        if claim["replayed"]:
            if claim["state"] == "completed" and claim.get("result_id"):
                try:
                    return await asyncio.to_thread(self.repository.get_preparation, scope, UUID(claim["result_id"]))
                except ReportRepositoryError as error:
                    raise _repository_error(error) from None
            raise PrepareError("OPERATION_IN_PROGRESS")

        # The only raw narrative read. It is never sent to a model, logger or DB.
        raw_text = payload.confirmed_text.get_secret_value()
        try:
            regex_text = redact(raw_text).text
        except ValueError:
            raise PrepareError("VALIDATION_FAILED") from None
        finally:
            del raw_text
        if not regex_text.strip():
            raise PrepareError("REDACTED_TEXT_EMPTY")
        try:
            name_result = await self.name_redactor.redact_identifiers(regex_text, "unknown")
        except ProviderAdapterError as error:
            raise _provider_error(error) from None
        redacted_text = name_result.text
        del regex_text, name_result
        if not redacted_text.strip():
            raise PrepareError("REDACTED_TEXT_EMPTY")
        # Recheck after the initial redactors, before language processing and
        # before any preparation/report text can be persisted.
        redacted_text = _integrity_checked_text(redacted_text)
        classification = await classify_redacted_language(redacted_text, self.language_model)
        try:
            if classification.language == "en":
                english_text, translation_status = redacted_text, "not_required"
            else:
                english_text = await self.translator.translate(redacted_text, classification.language)
                translation_status = "translated"
        except ProviderAdapterError as error:
            raise _provider_error(error) from None
        if translation_status == "translated":
            # Translation output is a separate persistence input. Recheck it
            # too, so newly introduced supported patterns cannot reach storage.
            english_text = _integrity_checked_text(english_text)
        prepared = PreparedText(redacted_source_text=redacted_text, english_text=english_text,
                                language=classification.language, language_source=classification.language_source,
                                translation_status=translation_status)
        context = ReportContextAssessment()
        remaining = PREPARE_DEADLINE_SECONDS - (perf_counter() - started) - 3
        if self.context_analyzer is not None and remaining > 0:
            try:
                extracted = await asyncio.wait_for(self.context_analyzer.assess(redacted_text, english_text),
                    timeout=min(CONTEXT_TIMEOUT_SECONDS, remaining))
                context = ReportContextAssessment.model_validate(extracted.model_dump(warnings=False))
            except Exception:
                context = ReportContextAssessment()
        # The optional model can exhaust its time budget waiting for a provider
        # slot. Explicit description times must still suppress repeat questions.
        context = with_explicit_time(context, english_text)
        # No model/database call receives payload.location. It ends at this
        # immediate coarsening boundary and only safe location reaches publish.
        location = _safe_location(transient_location, region=scope.region, country=country)
        # Release the only route-model/raw-coordinate references before any DB
        # call. Python cannot promise forensic memory zeroisation, but no later
        # collaborator receives the model or the transient coordinate object.
        del transient_location, payload
        try:
            published = await asyncio.to_thread(
                self.repository.publish_report_preparation, scope, draft_id=draft_id,
                operation_id=operation_id, generation=claim["generation"],
                lease_token=UUID(claim["lease_token"]), source_revision=source_revision,
                input_method=input_method, text=prepared, location=location, context=context,
            )
            return await asyncio.to_thread(self.repository.get_preparation, scope, UUID(published["preparation_id"]))
        except ReportRepositoryError as error:
            raise _repository_error(error) from None


def _repository_error(error: ReportRepositoryError) -> PrepareError:
    mapping = {
        "operation_conflict": "OPERATION_IN_PROGRESS", "draft_already_submitted": "REPORT_ALREADY_CREATED",
        "revision_regressed": "PREPARATION_STALE", "operation_superseded": "OPERATION_IN_PROGRESS",
        "lease_expired": "OPERATION_IN_PROGRESS", "preparation_stale": "PREPARATION_STALE",
        "preparation_used": "PREPARATION_CONSUMED", "preparation_expired": "PREPARATION_EXPIRED",
        "preparation_not_found": "RESOURCE_NOT_FOUND", "policy_unavailable": "PRIVACY_CONFIGURATION_UNAVAILABLE",
        "repository_unavailable": "STORAGE_UNAVAILABLE", "repository_invalid_input": "VALIDATION_FAILED",
    }
    return PrepareError(mapping.get(error.code, "STORAGE_UNAVAILABLE"))


def build_prepare_coordinator(user: CurrentUser, settings: Settings | None = None) -> PrepareCoordinator:
    """Construct real adapters only when the prepare route is called."""
    config = settings if settings is not None else get_settings()
    repository = build_report_repository(user, config)
    return PrepareCoordinator(repository=repository, name_redactor=GroqNameAddressRedactor(config),
                              translator=GroqTranslator(config), language_model=GroqLanguageModel(config),
                              context_analyzer=GroqContextAnalyzer(config))


def build_report_repository(user: CurrentUser, settings: Settings | None = None) -> ReportRepository:
    """Create the owner-bound repository from reviewed country policy only."""
    config = settings if settings is not None else get_settings()
    country = get_country(config.default_country)
    return ReportRepository(user, reporting_policy(country), settings=config)
