"""Mocked tests for the opt-in analysis tool framework."""

import asyncio
import json
from typing import Annotated, Literal
from uuid import UUID
from pathlib import Path

import httpx
import pytest
from pydantic import BaseModel, ConfigDict, Field

from app.agents.incident_analysis import tool_framework as framework
from app.agents.incident_analysis.job import IncidentAnalysisJob
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.tool_audit import AnalysisToolAuditRepository
from app.core.config import Settings
from app.modules.reports.provider_tools import (
    GroqIncidentAnalysisToolAnalyst,
    INCIDENT_ANALYSIS_TOOLS_SYSTEM_PROMPT,
)
from app.modules.reports.analysis_review import (
    MockIncidentAnalysisReviewer,
    MockIncidentAnalysisReviser,
)
from severity_support import default_severity_assessor

REPORT_ID = UUID("00000000-0000-4000-8000-000000000091")
TOKEN = UUID("00000000-0000-4000-8000-000000000092")
PRIVATE = "fictional report text sentinel"
SAFE_CONTEXT = framework.AnalysisToolContext(
    country="lk",
    region_bucket="countrywide",
    language="en",
)


class ToolArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    topic: Literal["safety", "procedure"]


class ToolResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    outcome: Literal["found", "no_result"]
    references: list[Annotated[str, Field(max_length=80)]] = Field(max_length=2)


class FreeTextArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    search_terms: str = Field(min_length=1, max_length=40)


class IdentifierArgs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    report_id: Literal["fictional-id"]


class MemoryAuditWriter:
    def __init__(self):
        self.events = []

    async def append(self, event):
        self.events.append(event)


class FakeAuditDatabase:
    def __init__(self):
        self.inserted = []

    def table(self, name):
        assert name == "incident_analysis_tool_audit"
        return self

    def insert(self, payload):
        self.inserted.append(payload)
        return self

    def execute(self):
        return type("Response", (), {"data": []})()


class FakeToolAnalyst:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def respond(self, **kwargs):
        self.calls.append(kwargs)
        return self.responses.pop(0)


class FakeToolRunner:
    is_available = True

    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    async def analyze(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.result


class FakeAnalysisRepository:
    def __init__(self):
        self.calls = []
        self.report = type("Report", (), {
            "english_text": PRIVATE,
            "redacted_source_text": "redacted fixture",
            "subject": "me",
            "time_period": "morning",
        })()

    def start_report_analysis(self, report_id, country, region):
        self.calls.append(("start", report_id, country, region))
        return type("Claim", (), {"state": "pending", "generation_token": TOKEN})()

    def get_report_analysis_input(self, report_id, country, region):
        self.calls.append(("read", report_id, country, region))
        return self.report

    def complete_report_analysis(self, *args, **kwargs):
        self.calls.append(("complete", args, kwargs))

    def fail_report_analysis(self, *args):
        self.calls.append(("fail", args))


class FakeClassifier:
    def __init__(self, result=None):
        self.result = result or analysis()
        self.calls = []

    async def classify(self, **kwargs):
        self.calls.append(kwargs)
        return self.result


def analysis(**changes):
    return IncidentAnalysisOutput.model_validate({
        "incident_type": "physical_harassment",
        "severity": "low",
        "confidence": 0.75,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "A fictional incident is described.",
        **changes,
    })


def analysis_payload(value=None):
    payload = (value or analysis()).model_dump(mode="python")
    payload["confidence"] = float(payload["confidence"])
    return payload


def register_tool(registry, execute, *, name="fixture_tool", feature_flag="report_tool_legal_info_enabled"):
    registry.register(framework.AnalysisToolDefinition(
        name=name,
        description="A fictional test lookup.",
        arguments_model=ToolArgs,
        result_model=ToolResult,
        timeout_seconds=0.1,
        feature_flag=feature_flag,
        execute=execute,
        summarize=lambda result: result.outcome,
    ))


def settings(**overrides):
    return Settings(
        _env_file=None,
        app_env="test",
        report_analysis_tools_enabled=True,
        report_tool_legal_info_enabled=True,
        report_tool_support_resources_enabled=True,
        **overrides,
    )


def test_legal_and_support_tools_are_registered_but_all_tool_flags_default_off():
    current = Settings(_env_file=None, app_env="test")
    registry = build_registry()
    assert registry.get("lookup_legal_info") is not None
    assert registry.get("lookup_support_resources") is not None
    assert registry.enabled_tools(
        current,
        framework.AnalysisToolContext(country="lk"),
    ) == []
    assert current.report_analysis_tools_enabled is False
    assert current.report_tool_similar_cases_enabled is False
    assert current.report_tool_legal_info_enabled is False
    assert current.report_tool_support_resources_enabled is False


def test_tool_limits_are_hard_capped_in_settings():
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="test", report_analysis_tool_max_steps=4)
    with pytest.raises(ValueError):
        Settings(_env_file=None, app_env="test", report_analysis_deadline_seconds=91)


def build_registry():
    return framework.build_analysis_tool_registry()


def test_registry_rejects_free_text_and_sensitive_argument_schemas():
    async def execute(args, context):
        return ToolResult(outcome="found", references=[])

    with pytest.raises(ValueError, match="tool_schema_values_must_be_enumerated"):
        framework.AnalysisToolDefinition(
            name="free_text_tool",
            description="Rejected free text.",
            arguments_model=FreeTextArgs,
            result_model=ToolResult,
            timeout_seconds=0.1,
            feature_flag="report_tool_legal_info_enabled",
            execute=execute,
            summarize=lambda result: result.outcome,
        )
    with pytest.raises(ValueError, match="tool_schema_sensitive_field"):
        framework.AnalysisToolDefinition(
            name="identifier_tool",
            description="Rejected identifier.",
            arguments_model=IdentifierArgs,
            result_model=ToolResult,
            timeout_seconds=0.1,
            feature_flag="report_tool_legal_info_enabled",
            execute=execute,
            summarize=lambda result: result.outcome,
        )


@pytest.mark.asyncio
async def test_loop_validates_args_and_injects_only_safe_context_to_tool():
    calls = []

    async def execute(args, context):
        calls.append((args, context))
        return ToolResult(outcome="found", references=["verified-source"])

    registry = framework.AnalysisToolRegistry()
    register_tool(registry, execute)
    audit = MemoryAuditWriter()
    analyst = FakeToolAnalyst([
        {
            "kind": "tool_call",
            "tool_name": "fixture_tool",
            "arguments": {"topic": "procedure"},
        },
        {"kind": "analysis", "analysis": analysis_payload()},
    ])
    runner = framework.AnalysisToolLoop(
        analyst=analyst,
        registry=registry,
        executor=framework.AnalysisToolExecutor(registry, audit),
        settings=settings(),
        context=SAFE_CONTEXT,
        max_steps=3,
        deadline_seconds=2,
    )

    result = await runner.analyze(
        english_text=PRIVATE,
        redacted_source_text="redacted fixture",
        subject="me",
        time_period="morning",
    )

    assert result.analysis.severity == "low"
    assert len(calls) == 1
    assert calls[0][0] == ToolArgs(topic="procedure")
    assert calls[0][1] == SAFE_CONTEXT
    assert PRIVATE not in json.dumps(calls[0][0].model_dump(mode="json"))
    assert PRIVATE not in json.dumps(calls[0][1].model_dump(mode="json"))
    assert [event.status for event in audit.events] == ["started", "success"]
    assert all(PRIVATE not in json.dumps(event.model_dump(mode="json")) for event in audit.events)
    assert analyst.calls[1]["observations"][0].result == {
        "outcome": "found",
        "references": ["verified-source"],
    }


@pytest.mark.asyncio
async def test_invalid_args_are_rejected_without_execution_and_error_is_returned():
    executed = []
    audit = MemoryAuditWriter()

    async def execute(args, context):
        executed.append(True)
        return ToolResult(outcome="found", references=[])

    registry = framework.AnalysisToolRegistry()
    register_tool(registry, execute)
    analyst = FakeToolAnalyst([
        {
            "kind": "tool_call",
            "tool_name": "fixture_tool",
            "arguments": {"topic": PRIVATE},
        },
        {"kind": "analysis", "analysis": analysis_payload()},
    ])
    runner = framework.AnalysisToolLoop(
        analyst=analyst,
        registry=registry,
        executor=framework.AnalysisToolExecutor(registry, audit),
        settings=settings(),
        context=SAFE_CONTEXT,
        max_steps=3,
        deadline_seconds=2,
    )

    with pytest.raises(framework.AnalysisToolError):
        await runner.analyze(
            english_text=PRIVATE,
            redacted_source_text="redacted fixture",
            subject="me",
            time_period="morning",
        )

    assert executed == []
    assert analyst.calls[1]["observations"][0].error_code == "invalid_arguments"
    assert audit.events[0].status == "rejected"
    assert audit.events[0].validated_arguments is None
    assert PRIVATE not in json.dumps([event.model_dump(mode="json") for event in audit.events])


@pytest.mark.asyncio
async def test_tool_exception_is_audited_without_exception_text_and_fails_closed(caplog):
    async def execute(args, context):
        raise RuntimeError(PRIVATE)

    registry = framework.AnalysisToolRegistry()
    register_tool(registry, execute)
    audit = MemoryAuditWriter()
    analyst = FakeToolAnalyst([
        {
            "kind": "tool_call",
            "tool_name": "fixture_tool",
            "arguments": {"topic": "safety"},
        },
        {"kind": "analysis", "analysis": analysis_payload()},
    ])
    runner = framework.AnalysisToolLoop(
        analyst=analyst,
        registry=registry,
        executor=framework.AnalysisToolExecutor(registry, audit),
        settings=settings(),
        context=SAFE_CONTEXT,
        max_steps=3,
        deadline_seconds=2,
    )

    with pytest.raises(framework.AnalysisToolError):
        await runner.analyze(
            english_text=PRIVATE,
            redacted_source_text="redacted fixture",
            subject="me",
            time_period="morning",
        )

    assert [event.status for event in audit.events] == ["started", "unavailable"]
    assert PRIVATE not in json.dumps([event.model_dump(mode="json") for event in audit.events])
    assert PRIVATE not in caplog.text
    assert analyst.calls[1]["observations"][0].error_code == "tool_unavailable"


@pytest.mark.asyncio
async def test_unknown_tool_is_rejected_without_persisting_its_name_or_arguments():
    audit = MemoryAuditWriter()
    registry = framework.AnalysisToolRegistry()
    executor = framework.AnalysisToolExecutor(registry, audit)
    outcome = await executor.execute(
        framework.AnalysisToolCall(
            kind="tool_call",
            tool_name="unknown_fixture",
            arguments={"text": PRIVATE},
        ),
        context=SAFE_CONTEXT,
        enabled_tool_names=frozenset(),
    )
    assert outcome.error_code == "unknown_tool"
    assert audit.events[0].tool_name == "unknown"
    assert audit.events[0].validated_arguments is None
    assert PRIVATE not in json.dumps(audit.events[0].model_dump(mode="json"))


@pytest.mark.asyncio
async def test_audit_repository_writes_only_unlinkable_safe_event_fields():
    database = FakeAuditDatabase()
    writer = AnalysisToolAuditRepository(client=database)
    event = framework.AnalysisToolAuditEvent(
        audit_ref=UUID("00000000-0000-4000-8000-000000000093"),
        tool_name="fixture_tool",
        validated_arguments={"topic": "safety"},
        status="success",
        result_summary="found",
        latency_ms=7,
    )

    await writer.append(event)

    assert len(database.inserted) == 1
    assert set(database.inserted[0]) == {
        "audit_ref", "tool_name", "validated_arguments", "status",
        "result_summary", "latency_ms",
    }
    assert not any(
        field in database.inserted[0]
        for field in ("report_id", "user_id", "owner_id", "identity", "coordinates")
    )
    assert PRIVATE not in json.dumps(database.inserted[0])


def test_audit_schema_rejects_sensitive_or_free_text_arguments():
    with pytest.raises(ValueError, match="tool_audit_argument_key_invalid"):
        framework.AnalysisToolAuditEvent(
            audit_ref=UUID("00000000-0000-4000-8000-000000000094"),
            tool_name="fixture_tool",
            validated_arguments={"english_text": PRIVATE},
            status="success",
            result_summary="found",
            latency_ms=3,
        )


def test_audit_migration_is_service_only_append_only_and_unlinkable():
    sql = (
        Path(__file__).parents[1]
        / "app"
        / "db"
        / "migrations"
        / "008_incident_analysis_tool_audit.sql"
    ).read_text(encoding="utf-8").lower()

    assert "create table public.incident_analysis_tool_audit" in sql
    assert "enable row level security" in sql
    assert "grant insert, select" in sql
    assert "revoke update, delete, truncate" in sql
    assert "report_id" not in sql
    assert "user_id" not in sql
    assert "foreign key" not in sql


@pytest.mark.asyncio
async def test_max_steps_and_one_call_per_tool_are_enforced():
    executions = []

    async def execute(args, context):
        executions.append(True)
        return ToolResult(outcome="found", references=[])

    registry = framework.AnalysisToolRegistry()
    register_tool(registry, execute, name="first_tool")
    register_tool(registry, execute, name="second_tool", feature_flag="report_tool_support_resources_enabled")
    analyst = FakeToolAnalyst([
        {"kind": "tool_call", "tool_name": "first_tool", "arguments": {"topic": "safety"}},
        {"kind": "tool_call", "tool_name": "second_tool", "arguments": {"topic": "safety"}},
    ])
    audit = MemoryAuditWriter()
    runner = framework.AnalysisToolLoop(
        analyst=analyst,
        registry=registry,
        executor=framework.AnalysisToolExecutor(registry, audit),
        settings=settings(),
        context=SAFE_CONTEXT,
        max_steps=1,
        deadline_seconds=2,
    )

    with pytest.raises(framework.AnalysisToolError):
        await runner.analyze(
            english_text="Fictional report.",
            redacted_source_text="Redacted fixture.",
            subject="me",
            time_period="morning",
        )

    assert len(executions) == 1
    assert len(analyst.calls) == 2
    assert audit.events[-1].status == "rejected"
    assert audit.events[-1].result_summary == "rejected"


@pytest.mark.asyncio
async def test_overall_tool_loop_deadline_is_enforced():
    registry = framework.AnalysisToolRegistry()

    async def execute(args, context):
        return ToolResult(outcome="found", references=[])

    register_tool(registry, execute)

    class SlowAnalyst:
        async def respond(self, **kwargs):
            await asyncio.sleep(0.1)

    runner = framework.AnalysisToolLoop(
        analyst=SlowAnalyst(),
        registry=registry,
        executor=framework.AnalysisToolExecutor(registry, MemoryAuditWriter()),
        settings=settings(),
        context=SAFE_CONTEXT,
        max_steps=3,
        deadline_seconds=0.01,
    )

    with pytest.raises(framework.AnalysisToolError):
        await runner.analyze(
            english_text="Fictional report.",
            redacted_source_text="Redacted fixture.",
            subject="me",
            time_period="night",
        )


@pytest.mark.asyncio
async def test_groq_tool_analyst_uses_json_protocol_without_native_tools():
    response = {
        "kind": "analysis",
        "analysis": analysis_payload(),
    }
    calls = []

    def provider(request):
        calls.append(request)
        return httpx.Response(200, json={
            "choices": [{
                "finish_reason": "stop",
                "message": {"content": json.dumps(response)},
            }],
        })

    settings_with_provider = Settings(
        _env_file=None,
        app_env="test",
        groq_api_key="fictional-provider-test-credential",
        groq_translation_model="fixture/model",
    )
    analyst = GroqIncidentAnalysisToolAnalyst(
        settings_with_provider,
        transport=httpx.MockTransport(provider),
    )
    result = await analyst.respond(
        analyst_input=framework.AnalysisToolInput(
            english_text=PRIVATE,
            redacted_source_text="redacted fixture",
            subject="me",
            time_period="morning",
        ),
        available_tools=[],
        observations=[],
    )

    assert result.kind == "analysis"
    body = json.loads(calls[0].content)
    assert body["model"] == "fixture/model"
    assert body["tools"] == []
    assert body["tool_choice"] == "none"
    assert body["messages"][0]["content"] == INCIDENT_ANALYSIS_TOOLS_SYSTEM_PROMPT
    sent = json.loads(body["messages"][1]["content"])
    assert set(sent) == {"analyst_input", "available_tools", "tool_observations"}
    assert PRIVATE in sent["analyst_input"]["english_text"]


@pytest.mark.asyncio
async def test_tool_exception_falls_back_to_baseline_and_cannot_lower_signals():
    repository = FakeAnalysisRepository()
    baseline = FakeClassifier(analysis(severity="medium", red_flags=["weapon"]))
    runner = FakeToolRunner(error=RuntimeError(PRIVATE))
    job = IncidentAnalysisJob(
        repository,
        baseline,
        MockIncidentAnalysisReviewer([{
            "reason_code": "agree", "factor_values": {"weapon_involved": "yes"},
        }]),
        MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor("medium"),
        model_id="fixture-model",
        tool_runner=runner,
    )

    await job(REPORT_ID, "lk", "western")

    assert len(runner.calls) == 1
    assert set(runner.calls[0]) == {
        "english_text", "redacted_source_text", "subject", "time_period",
        "reporter_language", "mandatory_tool_calls", "lookup_policy",
    }
    complete = next(call for call in repository.calls if call[0] == "complete")
    assert complete[1][4].severity == "medium"
    assert complete[1][4].red_flags == ["weapon"]
    assert complete[2]["escalate"] is True


@pytest.mark.asyncio
async def test_successful_tool_adds_red_flags_without_changing_agent_severity():
    repository = FakeAnalysisRepository()
    baseline = FakeClassifier(analysis(severity="medium"))
    runner = FakeToolRunner(result=analysis(severity="high", red_flags=["weapon"]))
    assessor = default_severity_assessor("medium")
    job = IncidentAnalysisJob(
        repository,
        baseline,
        MockIncidentAnalysisReviewer([{
            "reason_code": "agree", "factor_values": {"weapon_involved": "yes"},
        }]),
        MockIncidentAnalysisReviser(),
        severity_assessor=assessor,
        model_id="fixture-model",
        tool_runner=runner,
    )

    await job(REPORT_ID, "lk", "western")

    complete = next(call for call in repository.calls if call[0] == "complete")
    assert complete[1][4].severity == "medium"
    assert complete[1][4].red_flags == ["weapon"]
    assert complete[2]["escalate"] is True
    assert assessor.calls[0]["red_flags"] == []


@pytest.mark.asyncio
async def test_flags_off_leave_existing_job_path_unchanged():
    repository = FakeAnalysisRepository()
    baseline = FakeClassifier()
    runner = FakeToolRunner(result=analysis(severity="high", red_flags=["weapon"]))
    runner.is_available = False
    job = IncidentAnalysisJob(
        repository,
        baseline,
        MockIncidentAnalysisReviewer([{
            "reason_code": "agree", "factor_values": {"physical_contact": "no"},
        }]),
        MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor("low"),
        model_id="fixture-model",
        tool_runner=runner,
    )

    await job(REPORT_ID, "lk", "western")

    assert len(baseline.calls) == 1
    assert runner.calls == []
    complete = next(call for call in repository.calls if call[0] == "complete")
    assert complete[1][4].severity == "low"
    assert complete[2]["escalate"] is False


@pytest.mark.asyncio
async def test_global_deadline_covers_reviewer_and_fails_analysis_for_human_review():
    repository = FakeAnalysisRepository()
    baseline = FakeClassifier()

    class SlowToolRunner:
        is_available = True

        async def analyze(self, **kwargs):
            return analysis()

    class SlowReviewer:
        async def review(self, **kwargs):
            await asyncio.sleep(0.1)

    job = IncidentAnalysisJob(
        repository,
        baseline,
        SlowReviewer(),
        MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor(),
        model_id="fixture-model",
        tool_runner=SlowToolRunner(),
        tool_deadline_seconds=0.05,
    )
    await job(REPORT_ID, "lk", "western")

    assert any(call[0] == "fail" for call in repository.calls)
