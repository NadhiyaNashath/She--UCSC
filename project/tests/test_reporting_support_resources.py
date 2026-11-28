"""Mocked tests for verified support-resource data and tool boundaries."""

import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID

import pytest

from app.agents.incident_analysis import tool_framework
from app.agents.incident_analysis.job import IncidentAnalysisJob
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.core.countries import get_country
from app.modules.support_resources.repository import SupportResourceRepository
from app.modules.support_resources.router import support_resources_health
from app.modules.support_resources.service import (
    EMERGENCY_RESOURCE_CATEGORIES,
    SupportResourceLookup,
    support_resource_tool,
)
from app.modules.reports.provider_tools import INCIDENT_ANALYSIS_TOOLS_SYSTEM_PROMPT
from app.modules.reports.analysis_review import (
    IncidentAnalysisReview,
    MockIncidentAnalysisReviser,
)
from scripts.import_support_resources import emit_sql, read_validated_rows
from app.core.config import Settings
from severity_support import default_severity_assessor

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)
DISTRICTS = sorted(get_country("lk").districts)
CONTEXT = tool_framework.AnalysisToolContext(
    country="lk",
    region_bucket="countrywide",
    language="si",
)
PRIVATE_CONTACT_SENTINEL = "fictional-contact-sentinel"
RESOURCE_ID = "00000000-0000-4000-8000-000000000101"


def row(resource_id=RESOURCE_ID, **changes):
    return {
        "resource_id": resource_id,
        "country": "lk",
        "category": "helpline",
        "name_si": "Fictional Sinhala service",
        "name_ta": "Fictional Tamil service",
        "name_en": "Fictional English service",
        "contact_details": {
            "phones": [PRIVATE_CONTACT_SENTINEL],
            "emails": ["fictional@example.invalid"],
            "websites": ["https://example.invalid/help"],
            "addresses": {"en": "Fictional address"},
        },
        "languages_supported": ["si", "en"],
        "districts_served": DISTRICTS,
        "hours": "Fictional verified hours",
        "hours_language": "en",
        "source_url": "https://example.invalid/source",
        "verified_by": "fictional-curator-role",
        "verified_at": (NOW - timedelta(days=1)).isoformat(),
        "reverify_by": (NOW + timedelta(days=30)).isoformat(),
        "active": True,
        **changes,
    }


class FakeResourceRepository:
    def __init__(self, rows=()):
        self.rows = list(rows)
        self.queries = []

    @staticmethod
    def countrywide_districts():
        return DISTRICTS

    def find_verified(self, *, categories):
        self.queries.append(tuple(categories))
        return [item for item in self.rows if item.get("category") in categories]

    def get_countrywide_emergency_resources(self):
        return self.find_verified(categories=["helpline", "police", "medical"])


class FakeAuditWriter:
    def __init__(self):
        self.events = []

    async def append(self, event):
        self.events.append(event)


class FakeToolAnalyst:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def respond(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def analysis_payload():
    return {
        "incident_type": "unsafe_environment",
        "severity": "medium",
        "confidence": 0.75,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "A fictional incident was described.",
    }


def lookup(rows):
    return SupportResourceLookup(
        FakeResourceRepository(rows),
        clock=lambda: NOW,
    )


def test_resource_lookup_ranks_region_language_and_category_deterministically():
    exact = row(
        resource_id="00000000-0000-4000-8000-000000000102",
        category="shelter",
        languages_supported=["si"],
        name_si="Fictional exact-language resource",
    )
    fallback = row(
        resource_id="00000000-0000-4000-8000-000000000103",
        category="shelter",
        languages_supported=["en"],
        name_en="Fictional English fallback",
    )
    district_only = row(
        resource_id="00000000-0000-4000-8000-000000000104",
        category="shelter",
        districts_served=["colombo"],
    )
    service = lookup([fallback, district_only, exact])

    result, cards = service.lookup("shelter", CONTEXT)

    assert result.status == "found"
    assert [str(card.resource_id) for card in cards] == [
        exact["resource_id"], fallback["resource_id"],
    ]
    assert cards[0].display_language == "si"
    assert cards[1].display_language == "en"
    assert all(card.category == "shelter" for card in cards)


def test_expired_unverified_inactive_and_future_verified_rows_are_excluded():
    service = lookup([
        row(resource_id="00000000-0000-4000-8000-000000000111",
            reverify_by=NOW.isoformat()),
        row(resource_id="00000000-0000-4000-8000-000000000112",
            verified_by="  "),
        row(resource_id="00000000-0000-4000-8000-000000000113",
            active=False),
        row(resource_id="00000000-0000-4000-8000-000000000114",
            verified_at=(NOW + timedelta(seconds=1)).isoformat()),
    ])

    result, cards = service.lookup("helpline", CONTEXT)

    assert result.status == "no_result"
    assert cards == []


def test_query_layer_filters_active_verified_dates_and_countrywide_region():
    class Query:
        def __init__(self, calls):
            self.calls = calls
            self.data = []

        def __getattr__(self, name):
            def operation(*args):
                self.calls.append((name, args))
                return self
            return operation

    class Db:
        def __init__(self):
            self.calls = []
            self.query = Query(self.calls)

        def table(self, name):
            self.calls.append(("table", (name,)))
            return self.query

    db = Db()
    repository = SupportResourceRepository(client=db, clock=lambda: NOW)
    assert repository.find_verified(categories=["police"]) == []
    assert ("eq", ("active", True)) in db.calls
    assert ("lte", ("verified_at", NOW.isoformat())) in db.calls
    assert ("gt", ("reverify_by", NOW.isoformat())) in db.calls
    assert ("contains", ("districts_served", DISTRICTS)) in db.calls
    assert ("in_", ("category", ["police"])) in db.calls


def test_empty_table_and_health_state_are_explicit():
    service = lookup([])
    result, cards = service.lookup("helpline", CONTEXT)
    assert result.status == "no_result"
    assert cards == []
    assert service.emergency_health_status() == "not_configured"


@pytest.mark.asyncio
async def test_model_observes_only_resource_ids_and_categories_and_call_is_audited():
    service = lookup([row()])
    definition = support_resource_tool(service)
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(definition)
    audit = FakeAuditWriter()
    observation = await tool_framework.AnalysisToolExecutor(
        registry, audit,
    ).execute(
        tool_framework.AnalysisToolCall(
            kind="tool_call",
            tool_name="lookup_support_resources",
            arguments={"category": "helpline"},
        ),
        context=CONTEXT,
        enabled_tool_names=frozenset({"lookup_support_resources"}),
    )

    encoded = json.dumps(observation.model_dump(mode="json"))
    assert observation.status == "success"
    assert observation.result == {
        "status": "found",
        "resources": [{"resource_id": RESOURCE_ID, "category": "helpline"}],
    }
    assert PRIVATE_CONTACT_SENTINEL not in encoded
    assert "Fictional English service" not in encoded
    assert "example.invalid" not in encoded
    assert [event.status for event in audit.events] == ["started", "success"]
    assert all(event.validated_arguments == {"category": "helpline"} for event in audit.events)


@pytest.mark.asyncio
async def test_category_args_reject_free_text_without_querying():
    repository = FakeResourceRepository([row()])
    service = SupportResourceLookup(repository, clock=lambda: NOW)
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(support_resource_tool(service))
    audit = FakeAuditWriter()
    observation = await tool_framework.AnalysisToolExecutor(
        registry, audit,
    ).execute(
        tool_framework.AnalysisToolCall(
            kind="tool_call",
            tool_name="lookup_support_resources",
            arguments={"category": "fictional free text"},
        ),
        context=CONTEXT,
        enabled_tool_names=frozenset({"lookup_support_resources"}),
    )
    assert observation.error_code == "invalid_arguments"
    assert repository.queries == []


@pytest.mark.asyncio
async def test_immediate_danger_forces_emergency_categories_and_logs_not_configured(monkeypatch):
    repository = FakeResourceRepository([])
    service = SupportResourceLookup(repository, clock=lambda: NOW)
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(support_resource_tool(service))
    audit = FakeAuditWriter()
    analyst = FakeToolAnalyst({
        "kind": "analysis",
        "analysis": analysis_payload(),
        "resource_ids": [],
    })
    runner = tool_framework.AnalysisToolLoop(
        analyst=analyst,
        registry=registry,
        executor=tool_framework.AnalysisToolExecutor(registry, audit),
        settings=Settings(
            _env_file=None,
            app_env="test",
            report_analysis_tools_enabled=True,
            report_tool_support_resources_enabled=True,
        ),
        context=CONTEXT,
        max_steps=3,
        deadline_seconds=5,
    )
    required = [
        tool_framework.AnalysisToolCall(
            kind="tool_call",
            tool_name="lookup_support_resources",
            arguments={"category": category},
        )
        for category in EMERGENCY_RESOURCE_CATEGORIES
    ]
    log_messages = []
    monkeypatch.setattr(tool_framework._LOG, "warning", log_messages.append)

    result = await runner.analyze(
        english_text="Fictional report.",
        redacted_source_text="Fictional redacted report.",
        subject="me",
        time_period="unknown",
        reporter_language="si",
        mandatory_tool_calls=required,
    )

    assert result.emergency_resource_state == "not_configured"
    assert repository.queries == list((category,) for category in EMERGENCY_RESOURCE_CATEGORIES)
    assert len(audit.events) == 2 * len(EMERGENCY_RESOURCE_CATEGORIES)
    assert [item.result for item in analyst.calls[0]["observations"]] == [
        {"status": "no_result", "resources": []},
    ] * len(EMERGENCY_RESOURCE_CATEGORIES)
    assert "support_resources_emergency_not_configured status=not_configured" in log_messages
    assert all(PRIVATE_CONTACT_SENTINEL not in message for message in log_messages)


@pytest.mark.asyncio
async def test_model_resource_references_must_be_returned_ids_and_contact_fields_are_rejected():
    service = lookup([row()])
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(support_resource_tool(service))
    request = {
        "kind": "tool_call",
        "tool_name": "lookup_support_resources",
        "arguments": {"category": "helpline"},
    }

    class TwoResponses:
        def __init__(self, final):
            self.responses = [request, final]

        async def respond(self, **kwargs):
            return self.responses.pop(0)

    def runner(final):
        return tool_framework.AnalysisToolLoop(
            analyst=TwoResponses(final),
            registry=registry,
            executor=tool_framework.AnalysisToolExecutor(registry, FakeAuditWriter()),
            settings=Settings(
                _env_file=None,
                app_env="test",
                report_analysis_tools_enabled=True,
                report_tool_support_resources_enabled=True,
            ),
            context=CONTEXT,
            max_steps=3,
            deadline_seconds=5,
        )

    accepted = await runner({
        "kind": "analysis",
        "analysis": analysis_payload(),
        "resource_ids": [RESOURCE_ID],
    }).analyze(
        english_text="Fictional report.",
        redacted_source_text="Fictional source.",
        subject="me",
        time_period="unknown",
        reporter_language="si",
    )
    assert accepted.resource_ids == [RESOURCE_ID]

    with pytest.raises(tool_framework.AnalysisToolError):
        await runner({
            "kind": "analysis",
            "analysis": analysis_payload(),
            "resource_ids": ["00000000-0000-4000-8000-000000000999"],
        }).analyze(
            english_text="Fictional report.",
            redacted_source_text="Fictional source.",
            subject="me",
            time_period="unknown",
            reporter_language="si",
        )

    with pytest.raises(tool_framework.AnalysisToolError):
        await runner({
            "kind": "analysis",
            "analysis": analysis_payload(),
            "resource_ids": [RESOURCE_ID],
            "contact_details": {"phones": [PRIVATE_CONTACT_SENTINEL]},
        }).analyze(
            english_text="Fictional report.",
            redacted_source_text="Fictional source.",
            subject="me",
            time_period="unknown",
            reporter_language="si",
        )

    phone_summary = analysis_payload()
    phone_summary["summary_en"] = "Call 0770000000 for help."
    with pytest.raises(tool_framework.AnalysisToolError):
        await runner({
            "kind": "analysis",
            "analysis": phone_summary,
            "resource_ids": [],
        }).analyze(
            english_text="Fictional report.",
            redacted_source_text="Fictional source.",
            subject="me",
            time_period="unknown",
            reporter_language="si",
        )


def test_health_check_reports_not_configured_without_exposing_contacts(monkeypatch):
    class EmptyLookup:
        def __init__(self, repository):
            pass

        def emergency_health_status(self):
            return "not_configured"

    monkeypatch.setattr(
        "app.modules.support_resources.router.SupportResourceLookup",
        EmptyLookup,
    )
    log_messages = []
    monkeypatch.setattr(
        "app.modules.support_resources.router._LOG.warning",
        log_messages.append,
    )
    response = support_resources_health()
    assert response.model_dump() == {"status": "not_configured"}
    assert "support_resources_health status=not_configured" in log_messages
    assert all(PRIVATE_CONTACT_SENTINEL not in message for message in log_messages)


@pytest.mark.asyncio
async def test_job_forces_emergency_categories_and_reviewer_gets_no_resource_data():
    token = UUID("00000000-0000-4000-8000-000000000199")

    class Repository:
        def __init__(self):
            self.completed = False

        def start_report_analysis(self, report_id, country, region):
            return type("Claim", (), {"state": "pending", "generation_token": token})()

        def get_report_analysis_input(self, report_id, country, region):
            return type("Input", (), {
                "english_text": "Fictional immediate danger report.",
                "redacted_source_text": "Fictional redacted report.",
                "subject": "me",
                "time_period": "night",
                "language": "si",
            })()

        def complete_report_analysis(self, *args, **kwargs):
            self.completed = True

        def fail_report_analysis(self, *args):
            pytest.fail("The emergency lookup should not fail report analysis.")

    class Classifier:
        async def classify(self, **kwargs):
            return IncidentAnalysisOutput.model_validate(analysis_payload() | {
                "red_flags": ["in_danger_now"],
            })

    class Reviewer:
        def __init__(self):
            self.calls = []

        async def review(self, **kwargs):
            self.calls.append(kwargs)
            return IncidentAnalysisReview(
                reason_code="agree",
                factor_values={"physical_contact": "no"},
            )

    class Runner:
        is_available = True

        def __init__(self):
            self.calls = []

        def supports_tool(self, name):
            return name == "lookup_support_resources"

        async def analyze(self, **kwargs):
            self.calls.append(kwargs)
            return tool_framework.AnalysisToolRunResult(
                analysis=IncidentAnalysisOutput.model_validate(analysis_payload()),
                resource_ids=[],
                observations=[],
                emergency_resource_state="not_configured",
            )

    class CardLookup:
        def take_materialized_cards(self, resource_ids=None):
            return []

    repository = Repository()
    reviewer = Reviewer()
    runner = Runner()
    job = IncidentAnalysisJob(
        repository,
        Classifier(),
        reviewer,
        MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor("high"),
        model_id="fictional-model",
        tool_runner=runner,
        support_resource_lookup=CardLookup(),
    )

    result = await job(
        UUID("00000000-0000-4000-8000-000000000198"),
        "lk",
        "western",
    )

    assert [call.arguments["category"] for call in runner.calls[0]["mandatory_tool_calls"]] == [
        "helpline", "police", "medical",
    ]
    assert runner.calls[0]["reporter_language"] == "si"
    assert repository.completed
    assert result.emergency_state == "not_configured"
    assert reviewer.calls
    assert set(reviewer.calls[0]) == {
        "report_text",
        "incident_type",
        "red_flags",
        "assessments",
    }


def test_import_rejects_todo_template_and_validates_complete_rows(tmp_path):
    template = (
        Path(__file__).parents[1]
        / "data"
        / "support_resources.template.csv"
    )
    with pytest.raises(ValueError, match="row_2_incomplete"):
        read_validated_rows(template)

    complete = row()
    csv_path = tmp_path / "curated.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "resource_id", "category", "name_si", "name_ta", "name_en",
            "contact_details_json", "languages_supported_json",
            "districts_served_json", "hours", "hours_language", "source_url",
            "verified_by", "verified_at", "reverify_by", "active",
        ])
        writer.writeheader()
        writer.writerow({
            "resource_id": complete["resource_id"],
            "category": complete["category"],
            "name_si": complete["name_si"],
            "name_ta": complete["name_ta"],
            "name_en": complete["name_en"],
            "contact_details_json": json.dumps(complete["contact_details"]),
            "languages_supported_json": json.dumps(complete["languages_supported"]),
            "districts_served_json": json.dumps(complete["districts_served"]),
            "hours": complete["hours"],
            "hours_language": complete["hours_language"],
            "source_url": complete["source_url"],
            "verified_by": complete["verified_by"],
            "verified_at": complete["verified_at"],
            "reverify_by": complete["reverify_by"],
            "active": "true",
        })

    imported = read_validated_rows(csv_path)
    sql = emit_sql(imported)
    assert len(imported) == 1
    assert "begin;" in sql and "commit;" in sql
    assert "array['si','en']::text[]" in sql
    assert "support_resources" in sql
    assert PRIVATE_CONTACT_SENTINEL in sql


def test_template_and_migration_have_no_real_seed_data_and_service_read_only():
    sql = (
        Path(__file__).parents[1]
        / "app"
        / "db"
        / "migrations"
        / "009_support_resources.sql"
    ).read_text(encoding="utf-8").lower()
    template = (
        Path(__file__).parents[1] / "data" / "support_resources.template.csv"
    ).read_text(encoding="utf-8")
    assert "TODO" in template
    assert "create table public.support_resources" in sql
    assert "enable row level security" in sql
    assert "grant select" in sql
    assert "grant insert" not in sql
    assert "report_id" not in sql and "user_id" not in sql


def test_support_prompt_is_versioned_and_never_asks_model_for_contact_details():
    assert "analysis-tools-v4" in INCIDENT_ANALYSIS_TOOLS_SYSTEM_PROMPT
    assert "resource IDs and categories only" in INCIDENT_ANALYSIS_TOOLS_SYSTEM_PROMPT
    assert "Never invent or return contact names, phone numbers, addresses, hours, or URLs" in (
        INCIDENT_ANALYSIS_TOOLS_SYSTEM_PROMPT
    )
