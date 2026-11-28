"""Strict, opt-in tool protocol for post-submission incident analysis."""

import asyncio
import json
import logging
import re
from time import perf_counter
from typing import Any, Awaitable, Callable, Literal, Protocol, Union
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter as PydanticTypeAdapter,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.resource_lookup_mapping import AnalysisLookupPolicy

MAX_TOOL_STEPS = 3
MAX_TOOL_TIMEOUT_SECONDS = 2.0
MAX_TOOL_ARGUMENT_BYTES = 4096
MAX_TOOL_RESULT_BYTES = 8192
TOOL_MODEL_CALL_TIMEOUT_SECONDS = 8.0
_TOOL_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_UNGROUNDED_LEGAL_TEXT = re.compile(
    r"(?:https?://|\b(?:"
    r"penal\s+code|criminal\s+procedure|prevention\s+of\s+domestic\s+violence\s+act|"
    r"act\s+no\.?\s*\d+|section\s+\d+(?:\([a-z0-9]+\))?|article\s+\d+|"
    r"ordinance|statute|legislation|gazette|chapter\s+\d+|"
    r"under\s+(?:sri\s+lankan\s+|the\s+)?law|legally\s+entitled|"
    r"constitutes\s+an?\s+offen[cs]e|punishable\s+(?:by|under|with)|"
    r"imprisonment\s+of|liable\s+to\s+a\s+fine|seek\s+legal\s+advice"
    r")\b)",
    re.IGNORECASE,
)
_FORBIDDEN_FIELDS = frozenset({
    "reportid", "userid", "ownerid", "ownerhash", "caseid", "draftid",
    "operationid", "identity", "consent", "consentchoice", "subject",
    "timestamp", "exacttimestamp", "coordinates", "latitude", "longitude",
    "districtid", "gridid", "reporttext", "rawtext", "redactedtext",
    "englishtext", "sourcetext", "transcript", "referencecode", "query",
    "prompt", "narrative",
})
_LOG = logging.getLogger("safestep.report_analysis_tools")

ToolFeatureFlag = Literal[
    "report_tool_similar_cases_enabled",
    "report_tool_legal_info_enabled",
    "report_tool_support_resources_enabled",
]
ToolStatus = Literal["started", "success", "empty", "unavailable", "rejected"]
ToolResultSummary = Literal[
    "pending", "found", "no_result", "insufficient_data", "unavailable", "rejected",
]
ToolErrorCode = Literal[
    "unknown_tool",
    "invalid_arguments",
    "tool_disabled",
    "tool_unavailable",
    "tool_timeout",
    "repeated_tool",
    "step_limit",
    "missing_context",
]


class AnalysisToolContext(BaseModel):
    """Trusted, non-report context injected by application code."""

    model_config = ConfigDict(extra="forbid", strict=True)

    country: str = Field(pattern=r"^[a-z]{2}$")
    region_bucket: Literal["countrywide"] | None = None
    language: Literal["si", "ta", "en"] | None = None
    lookup_policy: AnalysisLookupPolicy | None = None


class AnalysisToolInput(BaseModel):
    """Only the analyst receives report text; tool executors never receive this model."""

    model_config = ConfigDict(extra="forbid", strict=True)

    english_text: str = Field(min_length=1, max_length=2000)
    redacted_source_text: str = Field(min_length=1, max_length=2000)
    subject: Literal["me", "someone_else"]
    time_period: Literal["morning", "afternoon", "evening", "night", "late_night", "unknown"]
    lookup_policy: AnalysisLookupPolicy | None = None


class AnalysisToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["tool_call"]
    tool_name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    arguments: dict[str, Any] = Field(max_length=32)


class AnalysisFinalResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["analysis"]
    analysis: IncidentAnalysisOutput
    resource_ids: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("resource_ids")
    @classmethod
    def validate_resource_ids(cls, values: list[str]) -> list[str]:
        try:
            parsed = [UUID(value) for value in values]
        except (TypeError, ValueError):
            raise ValueError("tool_resource_reference_invalid") from None
        if len(set(parsed)) != len(parsed):
            raise ValueError("tool_resource_reference_duplicate")
        return [str(value) for value in parsed]

    @model_validator(mode="after")
    def reject_contact_urls_in_summary(self):
        if re.search(r"(?:https?://|www\.)", self.analysis.summary_en, re.IGNORECASE):
            raise ValueError("tool_model_contact_data_rejected")
        return self


AnalysisToolResponse = Union[AnalysisToolCall, AnalysisFinalResponse]
_TOOL_RESPONSE_ADAPTER = PydanticTypeAdapter(AnalysisToolResponse)


class AnalysisToolObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    tool_name: str = Field(min_length=1, max_length=64)
    status: Literal["success", "empty", "unavailable", "rejected"]
    result: dict[str, Any] | None = None
    error_code: ToolErrorCode | None = None


class AnalysisToolRunResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    analysis: IncidentAnalysisOutput
    resource_ids: list[str] = Field(max_length=20)
    observations: list[AnalysisToolObservation] = Field(max_length=6)
    emergency_resource_state: Literal["not_requested", "ready", "not_configured", "unavailable"]


class AnalysisToolAuditEvent(BaseModel):
    """An unlinkable append-only event; never carries a report or user reference."""

    model_config = ConfigDict(extra="forbid", strict=True)

    audit_ref: UUID
    tool_name: str = Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_]{0,63}$")
    validated_arguments: dict[str, Any] | None = None
    status: ToolStatus
    result_summary: ToolResultSummary
    latency_ms: int = Field(ge=0, le=120000)

    @field_validator("validated_arguments")
    @classmethod
    def validate_serialized_arguments(cls, value, info: ValidationInfo):
        if value is None:
            return value

        def validate_node(node, depth=0):
            if depth > 4:
                raise ValueError("tool_audit_arguments_too_deep")
            if isinstance(node, dict):
                if len(node) > 32:
                    raise ValueError("tool_audit_arguments_too_large")
                for key, child in node.items():
                    normalized = re.sub(r"[^a-z0-9]", "", key.lower()) if isinstance(key, str) else ""
                    if (
                        not isinstance(key, str)
                        or not _TOOL_NAME.fullmatch(key)
                        or (
                            normalized in _FORBIDDEN_FIELDS
                            and not (
                                normalized == "subject"
                                and depth == 0
                                and info.data.get("tool_name") == "lookup_legal_info"
                                and isinstance(child, str)
                                and child in {"me", "someone_else"}
                            )
                        )
                    ):
                        raise ValueError("tool_audit_argument_key_invalid")
                    validate_node(child, depth + 1)
                return
            if isinstance(node, list):
                if len(node) > 32:
                    raise ValueError("tool_audit_arguments_too_large")
                for child in node:
                    validate_node(child, depth + 1)
                return
            if not isinstance(node, str) or not 1 <= len(node) <= 128:
                raise ValueError("tool_audit_argument_value_invalid")

        validate_node(value)
        return value


class AnalysisToolError(RuntimeError):
    """Fixed optional-tool failure; no provider, report, or database detail is retained."""

    def __init__(self):
        super().__init__("ANALYSIS_TOOL_FAILED")


class ToolAuditWriter(Protocol):
    async def append(self, event: AnalysisToolAuditEvent) -> None: ...


class ToolExecutor(Protocol):
    async def execute(
        self,
        request: AnalysisToolCall,
        *,
        context: AnalysisToolContext,
        enabled_tool_names: frozenset[str],
        audit_ref: UUID | None = None,
        rejection: ToolErrorCode | None = None,
        remaining_seconds: float = MAX_TOOL_TIMEOUT_SECONDS,
    ) -> AnalysisToolObservation: ...


class ToolCallingAnalyst(Protocol):
    async def respond(
        self,
        *,
        analyst_input: AnalysisToolInput,
        available_tools: list[dict[str, Any]],
        observations: list[AnalysisToolObservation],
    ) -> AnalysisToolResponse: ...


ToolArguments = type[BaseModel]
ToolResult = type[BaseModel]
ToolFunction = Callable[[BaseModel, AnalysisToolContext], Awaitable[BaseModel]]
ToolSummarizer = Callable[[BaseModel], ToolResultSummary]


def _resolve_schema_node(node: dict[str, Any], definitions: dict[str, Any]) -> dict[str, Any]:
    reference = node.get("$ref")
    if not reference:
        return node
    prefix = "#/$defs/"
    if not reference.startswith(prefix) or reference[len(prefix):] not in definitions:
        raise ValueError("tool_schema_reference_invalid")
    return definitions[reference[len(prefix):]]


def _validate_schema_model(
    model: type[BaseModel],
    *,
    arguments: bool,
    allowed_argument_fields: frozenset[str] = frozenset(),
) -> None:
    config = model.model_config
    if config.get("strict") is not True or config.get("extra") != "forbid":
        raise ValueError("tool_schema_must_be_strict")

    schema = model.model_json_schema(mode="validation")
    definitions = schema.get("$defs", {})

    def visit(source: dict[str, Any], seen: frozenset[str] = frozenset()) -> None:
        node = _resolve_schema_node(source, definitions)
        reference = source.get("$ref")
        if reference in seen:
            return
        if reference:
            seen = seen | {reference}

        if "anyOf" in node or "oneOf" in node:
            for variant in node.get("anyOf", node.get("oneOf", [])):
                if variant.get("type") == "null":
                    continue
                visit(variant, seen)
            return

        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                raise ValueError("tool_schema_extra_fields_allowed")
            for name, child in node.get("properties", {}).items():
                normalized = re.sub(r"[^a-z0-9]", "", name.lower())
                if normalized in _FORBIDDEN_FIELDS and name not in allowed_argument_fields:
                    raise ValueError("tool_schema_sensitive_field")
                visit(child, seen)
            return

        if node.get("type") == "array":
            if not isinstance(node.get("maxItems"), int):
                raise ValueError("tool_schema_array_must_be_bounded")
            visit(node.get("items", {}), seen)
            return

        enum_values = node.get("enum")
        if not isinstance(enum_values, list) or not enum_values:
            raise ValueError("tool_schema_values_must_be_enumerated")
        if any(not isinstance(value, str) or len(value) > 128 for value in enum_values):
            raise ValueError("tool_schema_enum_invalid")

    visit(schema)

    if arguments:
        encoded = json.dumps(schema, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
        if len(encoded) > MAX_TOOL_ARGUMENT_BYTES:
            raise ValueError("tool_schema_too_large")


def _validate_result_schema(model: type[BaseModel]) -> None:
    config = model.model_config
    if config.get("strict") is not True or config.get("extra") != "forbid":
        raise ValueError("tool_result_schema_must_be_strict")
    schema = model.model_json_schema(mode="validation")
    definitions = schema.get("$defs", {})

    def visit(source: dict[str, Any], seen: frozenset[str] = frozenset()) -> None:
        node = _resolve_schema_node(source, definitions)
        reference = source.get("$ref")
        if reference in seen:
            return
        if reference:
            seen = seen | {reference}
        if "anyOf" in node or "oneOf" in node:
            for variant in node.get("anyOf", node.get("oneOf", [])):
                if variant.get("type") == "null":
                    continue
                visit(variant, seen)
            return
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                raise ValueError("tool_result_extra_fields_allowed")
            for name, child in node.get("properties", {}).items():
                normalized = re.sub(r"[^a-z0-9]", "", name.lower())
                if normalized in _FORBIDDEN_FIELDS:
                    raise ValueError("tool_result_sensitive_field")
                visit(child, seen)
            return
        if node.get("type") == "array":
            if not isinstance(node.get("maxItems"), int):
                raise ValueError("tool_result_array_must_be_bounded")
            visit(node.get("items", {}), seen)
            return
        if "enum" in node:
            values = node["enum"]
            if (
                not isinstance(values, list)
                or not values
                or any(not isinstance(value, str) or len(value) > 128 for value in values)
            ):
                raise ValueError("tool_result_enum_invalid")
            return
        if node.get("type") == "string" and not isinstance(node.get("maxLength"), int):
            raise ValueError("tool_result_string_must_be_bounded")
        if node.get("type") in {"integer", "number"}:
            if not all(key in node for key in ("minimum", "maximum")):
                raise ValueError("tool_result_number_must_be_bounded")
        if node.get("type") == "boolean":
            return
        if node.get("type") not in {"string", "integer", "number", "boolean"}:
            raise ValueError("tool_result_schema_invalid")

    visit(schema)


class AnalysisToolDefinition:
    """One typed, bounded tool. Its executor receives no report fields."""

    def __init__(
        self,
        *,
        name: str,
        description: str,
        arguments_model: ToolArguments,
        result_model: ToolResult,
        timeout_seconds: float,
        feature_flag: ToolFeatureFlag,
        execute: ToolFunction,
        summarize: ToolSummarizer,
        requires_context: frozenset[Literal["region_bucket", "language"]] = frozenset(),
        allowed_argument_fields: frozenset[str] = frozenset(),
    ):
        if not _TOOL_NAME.fullmatch(name):
            raise ValueError("tool_name_invalid")
        if not isinstance(description, str) or not 1 <= len(description) <= 300:
            raise ValueError("tool_description_invalid")
        if feature_flag not in {
            "report_tool_similar_cases_enabled",
            "report_tool_legal_info_enabled",
            "report_tool_support_resources_enabled",
        }:
            raise ValueError("tool_feature_flag_invalid")
        if type(timeout_seconds) not in (int, float) or not 0 < timeout_seconds <= MAX_TOOL_TIMEOUT_SECONDS:
            raise ValueError("tool_timeout_out_of_bounds")
        if not callable(execute) or not callable(summarize):
            raise ValueError("tool_callable_invalid")
        if not requires_context.issubset({"region_bucket", "language"}):
            raise ValueError("tool_context_requirement_invalid")
        if not allowed_argument_fields.issubset({"subject"}):
            raise ValueError("tool_argument_field_allowlist_invalid")
        _validate_schema_model(
            arguments_model,
            arguments=True,
            allowed_argument_fields=allowed_argument_fields,
        )
        _validate_result_schema(result_model)
        self.name = name
        self.description = description
        self.arguments_model = arguments_model
        self.result_model = result_model
        self.timeout_seconds = float(timeout_seconds)
        self.feature_flag = feature_flag
        self.execute = execute
        self.summarize = summarize
        self.requires_context = requires_context
        self.allowed_argument_fields = allowed_argument_fields

    def catalog_entry(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "arguments_schema": self.arguments_model.model_json_schema(mode="validation"),
        }


class AnalysisToolRegistry:
    """Explicit registry populated by the worker composition root."""

    def __init__(self):
        self._tools: dict[str, AnalysisToolDefinition] = {}

    def register(self, tool: AnalysisToolDefinition) -> None:
        if tool.name in self._tools:
            raise ValueError("tool_name_duplicate")
        self._tools[tool.name] = tool

    def get(self, name: str) -> AnalysisToolDefinition | None:
        return self._tools.get(name)

    def enabled_tools(self, settings, context: AnalysisToolContext) -> list[AnalysisToolDefinition]:
        if not settings.report_analysis_tools_enabled:
            return []
        output = []
        for tool in self._tools.values():
            if not getattr(settings, tool.feature_flag, False):
                continue
            if "region_bucket" in tool.requires_context and context.region_bucket is None:
                continue
            if "language" in tool.requires_context and context.language is None:
                continue
            output.append(tool)
        return output


def build_analysis_tool_registry(
    *,
    support_resource_lookup=None,
    legal_info_lookup=None,
) -> AnalysisToolRegistry:
    """Register only reviewed tools; similar-case lookup remains external."""
    if support_resource_lookup is None:
        from app.modules.support_resources.repository import SupportResourceRepository
        from app.modules.support_resources.service import SupportResourceLookup

        support_resource_lookup = SupportResourceLookup(SupportResourceRepository())
    registry = AnalysisToolRegistry()
    from app.modules.support_resources.service import support_resource_tool

    registry.register(support_resource_tool(support_resource_lookup))
    if legal_info_lookup is None:
        from app.modules.legal_info.repository import LegalInfoRepository
        from app.modules.legal_info.service import LegalInfoLookup

        legal_info_lookup = LegalInfoLookup(
            LegalInfoRepository(),
            support_resource_lookup=support_resource_lookup,
        )
    from app.modules.legal_info.service import legal_info_tool

    registry.register(legal_info_tool(legal_info_lookup))
    return registry


class AnalysisToolExecutor:
    """Validates, bounds, invokes, and audits each tool call."""

    def __init__(self, registry: AnalysisToolRegistry, audit_writer: ToolAuditWriter):
        self._registry = registry
        self._audit_writer = audit_writer

    async def _append(self, event: AnalysisToolAuditEvent) -> None:
        try:
            await self._audit_writer.append(event)
        except Exception:
            raise AnalysisToolError() from None

    async def execute(
        self,
        request: AnalysisToolCall,
        *,
        context: AnalysisToolContext,
        enabled_tool_names: frozenset[str],
        audit_ref: UUID | None = None,
        rejection: ToolErrorCode | None = None,
        remaining_seconds: float = MAX_TOOL_TIMEOUT_SECONDS,
    ) -> AnalysisToolObservation:
        started = perf_counter()
        call_ref = audit_ref or uuid4()
        definition = self._registry.get(request.tool_name)
        safe_name = request.tool_name if definition is not None else "unknown"

        if definition is None:
            await self._append(AnalysisToolAuditEvent(
                audit_ref=call_ref, tool_name="unknown", status="rejected",
                result_summary="rejected", latency_ms=0,
            ))
            return AnalysisToolObservation(
                tool_name="unknown", status="rejected", error_code="unknown_tool",
            )

        try:
            arguments = definition.arguments_model.model_validate(request.arguments)
            argument_json = arguments.model_dump(mode="json")
            if len(json.dumps(argument_json, separators=(",", ":"), ensure_ascii=True).encode("utf-8")) > MAX_TOOL_ARGUMENT_BYTES:
                raise ValueError
        except (ValidationError, TypeError, ValueError):
            await self._append(AnalysisToolAuditEvent(
                audit_ref=call_ref, tool_name=safe_name, status="rejected",
                result_summary="rejected", latency_ms=0,
            ))
            return AnalysisToolObservation(
                tool_name=safe_name, status="rejected", error_code="invalid_arguments",
            )

        if rejection is not None:
            await self._append(AnalysisToolAuditEvent(
                audit_ref=call_ref, tool_name=safe_name,
                validated_arguments=argument_json, status="rejected",
                result_summary="rejected", latency_ms=0,
            ))
            return AnalysisToolObservation(
                tool_name=safe_name, status="rejected", error_code=rejection,
            )

        if safe_name not in enabled_tool_names:
            await self._append(AnalysisToolAuditEvent(
                audit_ref=call_ref, tool_name=safe_name,
                validated_arguments=argument_json, status="rejected",
                result_summary="rejected", latency_ms=0,
            ))
            return AnalysisToolObservation(
                tool_name=safe_name, status="rejected", error_code=rejection or "tool_disabled",
            )

        missing_context = (
            ("region_bucket" in definition.requires_context and context.region_bucket is None)
            or ("language" in definition.requires_context and context.language is None)
        )
        if missing_context:
            await self._append(AnalysisToolAuditEvent(
                audit_ref=call_ref, tool_name=safe_name,
                validated_arguments=argument_json, status="rejected",
                result_summary="rejected", latency_ms=0,
            ))
            return AnalysisToolObservation(
                tool_name=safe_name, status="rejected", error_code="missing_context",
            )

        if remaining_seconds <= 0:
            await self._append(AnalysisToolAuditEvent(
                audit_ref=call_ref, tool_name=safe_name,
                validated_arguments=argument_json, status="rejected",
                result_summary="rejected", latency_ms=0,
            ))
            return AnalysisToolObservation(
                tool_name=safe_name, status="rejected", error_code="tool_timeout",
            )

        await self._append(AnalysisToolAuditEvent(
            audit_ref=call_ref, tool_name=safe_name,
            validated_arguments=argument_json, status="started",
            result_summary="pending", latency_ms=0,
        ))

        status: ToolStatus = "unavailable"
        summary: ToolResultSummary = "unavailable"
        result_payload = None
        error_code: ToolErrorCode = "tool_unavailable"
        try:
            result = await asyncio.wait_for(
                definition.execute(arguments, context),
                timeout=min(definition.timeout_seconds, remaining_seconds),
            )
            if type(result) is not definition.result_model:
                result = definition.result_model.model_validate(result)
            result = definition.result_model.model_validate(result.model_dump(mode="python"))
            result_payload = result.model_dump(mode="json")
            encoded_result = json.dumps(
                result_payload, separators=(",", ":"), ensure_ascii=False,
            ).encode("utf-8")
            if len(encoded_result) > MAX_TOOL_RESULT_BYTES:
                raise ValueError
            summary = definition.summarize(result)
            if summary not in {"found", "no_result", "insufficient_data"}:
                raise ValueError
            status = "empty" if summary in {"no_result", "insufficient_data"} else "success"
            error_code = None
        except asyncio.TimeoutError:
            status, summary, error_code = "unavailable", "unavailable", "tool_timeout"
        except Exception:
            status, summary, error_code = "unavailable", "unavailable", "tool_unavailable"

        latency_ms = min(120000, max(0, round((perf_counter() - started) * 1000)))
        await self._append(AnalysisToolAuditEvent(
            audit_ref=call_ref, tool_name=safe_name,
            validated_arguments=argument_json, status=status,
            result_summary=summary, latency_ms=latency_ms,
        ))
        _LOG.info(
            "incident_analysis_tool_call tool_name=%s status=%s latency_ms=%d",
            safe_name,
            status,
            latency_ms,
        )
        return AnalysisToolObservation(
            tool_name=safe_name,
            status=status if status in {"success", "empty", "unavailable"} else "unavailable",
            result=result_payload if status in {"success", "empty"} else None,
            error_code=error_code,
        )


class AnalysisToolLoop:
    """Application-controlled model -> validated tool -> model loop."""

    def __init__(
        self,
        *,
        analyst: ToolCallingAnalyst,
        registry: AnalysisToolRegistry,
        executor: ToolExecutor,
        settings,
        context: AnalysisToolContext,
        max_steps: int,
        deadline_seconds: float,
    ):
        if type(max_steps) is not int or not 1 <= max_steps <= MAX_TOOL_STEPS:
            raise ValueError("tool_step_limit_out_of_bounds")
        if type(deadline_seconds) not in (int, float) or not 0 < deadline_seconds <= 90:
            raise ValueError("tool_deadline_out_of_bounds")
        self._analyst = analyst
        self._registry = registry
        self._executor = executor
        self._settings = settings
        self._context = context
        self._max_steps = max_steps
        self._deadline_seconds = float(deadline_seconds)

    @property
    def is_available(self) -> bool:
        return bool(self._registry.enabled_tools(self._settings, self._context))

    def supports_tool(self, name: str) -> bool:
        return any(
            definition.name == name
            for definition in self._registry.enabled_tools(self._settings, self._context)
        )

    async def analyze(
        self,
        *,
        english_text: str,
        redacted_source_text: str,
        subject: Literal["me", "someone_else"],
        time_period: Literal["morning", "afternoon", "evening", "night", "late_night", "unknown"],
        reporter_language: Literal["si", "ta", "en"] | None = None,
        mandatory_tool_calls: list[AnalysisToolCall] | None = None,
        lookup_policy: AnalysisLookupPolicy | None = None,
    ) -> AnalysisToolRunResult:
        effective_lookup_policy = (
            lookup_policy if lookup_policy is not None else self._context.lookup_policy
        )
        analyst_input_data = {
            "english_text": english_text,
            "redacted_source_text": redacted_source_text,
            "subject": subject,
            "time_period": time_period,
        }
        if effective_lookup_policy is not None:
            analyst_input_data["lookup_policy"] = effective_lookup_policy
        try:
            analyst_input = AnalysisToolInput.model_validate(analyst_input_data)
        except ValidationError:
            raise AnalysisToolError() from None

        context = AnalysisToolContext.model_validate({
            **self._context.model_dump(),
            "language": (
                reporter_language
                if reporter_language is not None
                else self._context.language
            ),
            "lookup_policy": effective_lookup_policy,
        })
        definitions = self._registry.enabled_tools(self._settings, context)
        if not definitions:
            raise AnalysisToolError() from None
        enabled_names = frozenset(tool.name for tool in definitions)
        catalog = [tool.catalog_entry() for tool in definitions]
        observations: list[AnalysisToolObservation] = []
        required_calls = mandatory_tool_calls or []
        if len(required_calls) > MAX_TOOL_STEPS:
            raise AnalysisToolError() from None
        used_names: set[str] = set()
        failed_optional_call = False
        started = asyncio.get_running_loop().time()
        tool_steps = 0

        for required_call in required_calls:
            if required_call.tool_name not in enabled_names:
                raise AnalysisToolError() from None
            definition = self._registry.get(required_call.tool_name)
            if definition is None:
                raise AnalysisToolError() from None
            try:
                definition.arguments_model.model_validate(required_call.arguments)
            except ValidationError:
                raise AnalysisToolError() from None
            remaining = self._deadline_seconds - (asyncio.get_running_loop().time() - started)
            if remaining <= 0:
                raise AnalysisToolError() from None
            observation = await self._executor.execute(
                required_call,
                context=context,
                enabled_tool_names=enabled_names,
                remaining_seconds=remaining,
            )
            observations.append(observation)
            used_names.add(required_call.tool_name)
            tool_steps += 1
            if observation.status in {"unavailable", "rejected"}:
                failed_optional_call = True

        emergency_state: Literal["not_requested", "ready", "not_configured", "unavailable"] = (
            "not_requested"
        )
        if required_calls:
            resource_ids = _observed_resource_ids(observations)
            if resource_ids:
                emergency_state = "ready"
            elif any(item.status == "unavailable" for item in observations):
                emergency_state = "unavailable"
                _LOG.warning(
                    "support_resources_emergency_lookup_unavailable code=lookup_unavailable",
                )
            else:
                emergency_state = "not_configured"
                _LOG.warning(
                    "support_resources_emergency_not_configured status=not_configured",
                )

        # A final analysis response is allowed after the last permitted tool step.
        for _ in range(self._max_steps + 1):
            remaining = self._deadline_seconds - (asyncio.get_running_loop().time() - started)
            if remaining <= 0:
                raise AnalysisToolError() from None
            try:
                response = await asyncio.wait_for(
                    self._analyst.respond(
                        analyst_input=analyst_input,
                        available_tools=catalog,
                        observations=list(observations),
                    ),
                    timeout=min(TOOL_MODEL_CALL_TIMEOUT_SECONDS, remaining),
                )
                response = _TOOL_RESPONSE_ADAPTER.validate_python(response)
            except Exception:
                raise AnalysisToolError() from None

            if isinstance(response, AnalysisFinalResponse):
                if failed_optional_call:
                    raise AnalysisToolError() from None
                if _UNGROUNDED_LEGAL_TEXT.search(response.analysis.summary_en):
                    raise AnalysisToolError() from None
                known_resource_ids = set(_observed_resource_ids(observations))
                if not set(response.resource_ids).issubset(known_resource_ids):
                    raise AnalysisToolError() from None
                return AnalysisToolRunResult(
                    analysis=IncidentAnalysisOutput.model_validate(response.analysis),
                    resource_ids=response.resource_ids,
                    observations=observations,
                    emergency_resource_state=emergency_state,
                )

            repeated = response.tool_name in used_names
            over_limit = tool_steps >= self._max_steps
            rejection: ToolErrorCode | None = (
                "repeated_tool" if repeated else
                "step_limit" if over_limit else
                "tool_unavailable" if failed_optional_call else None
            )
            if not repeated and not over_limit:
                tool_steps += 1
                used_names.add(response.tool_name)

            observation = await self._executor.execute(
                response,
                context=context,
                enabled_tool_names=enabled_names,
                rejection=rejection,
                remaining_seconds=(
                    self._deadline_seconds
                    - (asyncio.get_running_loop().time() - started)
                ),
            )
            observations.append(observation)
            if observation.status in {"unavailable", "rejected"}:
                failed_optional_call = True

        raise AnalysisToolError() from None


def tool_response_adapter() -> PydanticTypeAdapter:
    """Return a fresh adapter for provider and test code."""
    return PydanticTypeAdapter(AnalysisToolResponse)


def _observed_resource_ids(observations: list[AnalysisToolObservation]) -> list[str]:
    found = []
    for observation in observations:
        if observation.result is None:
            continue
        resources = observation.result.get("resources")
        if not isinstance(resources, list):
            continue
        for resource in resources:
            if isinstance(resource, dict) and isinstance(resource.get("resource_id"), str):
                try:
                    found.append(str(UUID(resource["resource_id"])))
                except ValueError:
                    continue
    return list(dict.fromkeys(found))
