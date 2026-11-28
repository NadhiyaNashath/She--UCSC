"""Mocked tests for the verified, structured legal-information lookup."""

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.agents.incident_analysis import tool_framework
from app.agents.incident_analysis.job import IncidentAnalysisJob
from app.agents.incident_analysis.resource_lookup_mapping import map_final_analysis
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.tool_framework import (
    AnalysisToolContext,
    AnalysisToolObservation,
    AnalysisToolRunResult,
)
from app.core.config import Settings
from app.modules.legal_info.schemas import (
    LEGAL_NOTICE_EN,
    LEGAL_NOTICE_SI,
    LEGAL_NOTICE_TA,
    LegalInfoArgs,
    LegalInfoToolResult,
)
from app.modules.legal_info.service import LegalInfoLookup, build_legal_query, legal_info_tool
from app.modules.support_resources.schemas import SupportResourceToolResult
from app.modules.reports.analysis_review import MockIncidentAnalysisReviewer, MockIncidentAnalysisReviser
from severity_support import default_severity_assessor
from scripts.evaluate_legal_retrieval import load_cases, summarize
from scripts.import_legal_corpus import chunk_document, emit_sql, read_metadata

NOW = datetime.now(timezone.utc)
ROOT = Path(__file__).resolve().parents[1]
SOURCE_ID = "00000000-0000-4000-8000-000000000101"
CHUNK_ID = "00000000-0000-4000-8000-000000000102"
RESOURCE_ID = "00000000-0000-4000-8000-000000000103"
FIXTURE_PASSAGE = "Fictional test fixture passage; not legal text."


def source_metadata(**updates):
    row = {
        "source_id": SOURCE_ID,
        "title": "Fictional test source",
        "jurisdiction": "LK",
        "citation": "Fixture citation",
        "source_url": "https://example.invalid/fixture",
        "language": "en",
        "version": "fixture",
        "version_date": "2020-01-01",
        "retrieved_at": (NOW - timedelta(days=30)).isoformat(),
        "verified_by": "fictional reviewer",
        "verified_at": (NOW - timedelta(days=1)).isoformat(),
        "reverify_by": (NOW + timedelta(days=30)).isoformat(),
        "active": True,
        "legal_categories": ["physical_violence", "reporting_procedure"],
        "incident_types": ["assault"],
        "red_flags": ["weapon"],
        "subjects": ["me"],
        "authority_types": ["police", "legal_aid"],
    }
    return {**row, **updates}


def source_row(**updates):
    metadata_updates = updates.pop("metadata_updates", {})
    metadata = source_metadata(**metadata_updates)
    return {
        "chunk_id": CHUNK_ID,
        "source_id": SOURCE_ID,
        "source_title": metadata["title"],
        "source_citation": metadata["citation"],
        "source_url": metadata["source_url"],
        "language": metadata["language"],
        "source_version": metadata["version"],
        "source_version_date": metadata["version_date"],
        "source_verified_at": metadata["verified_at"],
        "provision_citation": "Fixture section 1",
        "passage": FIXTURE_PASSAGE,
        "legal_categories": metadata["legal_categories"],
        "incident_types": metadata["incident_types"],
        "red_flags": metadata["red_flags"],
        "subjects": metadata["subjects"],
        "legal_sources": metadata,
        **updates,
    }


class FakeLegalRepository:
    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def find_candidates(self, *, categories, language):
        self.calls.append({"categories": categories, "language": language})
        return self.rows


class FakeSupportLookup:
    def __init__(self):
        self.categories = []

    def lookup(self, category, context):
        self.categories.append((category, context.language))
        return (
            SupportResourceToolResult(
                status="found",
                resources=[{"resource_id": RESOURCE_ID, "category": category}],
            ),
            [],
        )


class FakeAuditWriter:
    def __init__(self):
        self.events = []

    async def append(self, event):
        self.events.append(event)


def test_result_contains_verbatim_passage_citation_notices_and_verified_resource_ids():
    repository = FakeLegalRepository([source_row()])
    support = FakeSupportLookup()
    lookup = LegalInfoLookup(repository, support_resource_lookup=support, clock=lambda: NOW)
    args = LegalInfoArgs(
        incident_type="assault",
        red_flags=["weapon"],
        subject="me",
    )

    result = lookup.lookup(
        args,
        AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
    )

    assert result.status == "found"
    passage = result.passages[0]
    assert passage.passage == FIXTURE_PASSAGE
    assert passage.citation == "Fixture citation, Fixture section 1"
    assert passage.source_id == SOURCE_ID
    assert passage.source_url == "https://example.invalid/fixture"
    assert result.notice.model_dump() == {
        "si": LEGAL_NOTICE_SI,
        "ta": LEGAL_NOTICE_TA,
        "en": LEGAL_NOTICE_EN,
    }
    assert [item.authority_type for item in result.authorities] == ["police", "legal_aid"]
    assert all(item.support_resource_ids == [RESOURCE_ID] for item in result.authorities)
    assert support.categories == [("police", "en"), ("legal_aid", "en")]


def test_low_relevance_returns_no_source_but_keeps_all_three_notices():
    repository = FakeLegalRepository([source_row(metadata_updates={
        "incident_types": ["assault"],
        "red_flags": ["injury"],
        "subjects": ["me"],
    })])
    lookup = LegalInfoLookup(repository, clock=lambda: NOW)
    result = lookup.lookup(
        LegalInfoArgs(
            incident_type="theft",
            red_flags=["weapon"],
            subject="someone_else",
        ),
        AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
    )

    assert result.status == "no_relevant_source_found"
    assert result.passages == []
    assert result.authorities == []
    assert set(result.notice.model_dump()) == {"si", "ta", "en"}


def test_empty_corpus_and_unknown_language_degrade_to_no_relevant_source():
    lookup = LegalInfoLookup(FakeLegalRepository([]), clock=lambda: NOW)
    args = LegalInfoArgs(incident_type="unknown", red_flags=[], subject="me")

    empty = lookup.lookup(
        args,
        AnalysisToolContext(country="lk", region_bucket="countrywide", language="ta"),
    )
    unknown_language = lookup.lookup(
        args,
        AnalysisToolContext(country="lk", region_bucket="countrywide", language=None),
    )

    assert empty.status == "no_relevant_source_found"
    assert unknown_language.status == "no_relevant_source_found"


def test_expired_or_unverified_rows_are_never_returned():
    expired = source_row(metadata_updates={
        "reverify_by": (NOW - timedelta(seconds=1)).isoformat(),
    })
    future_verified = source_row(metadata_updates={
        "verified_at": (NOW + timedelta(seconds=1)).isoformat(),
    })
    inactive = source_row(metadata_updates={
        "active": False,
    })
    lookup = LegalInfoLookup(
        FakeLegalRepository([expired, future_verified, inactive]),
        clock=lambda: NOW,
    )

    result = lookup.lookup(
        LegalInfoArgs(incident_type="assault", red_flags=[], subject="me"),
        AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
    )

    assert result.status == "no_relevant_source_found"


def test_migration_010_aligns_verified_by_and_citation_with_importer():
    sql = (ROOT / "app/db/migrations/010_legal_info_corpus.sql").read_text(encoding="utf-8")
    assert "verified_by text not null" in sql
    assert "between 1 and 500" in sql
    assert "legal_reviewers" not in sql


@pytest.mark.asyncio
async def test_model_output_with_legal_text_is_rejected_and_falls_back_to_baseline():
    class FakeToolAnalyst:
        async def respond(self, **kwargs):
            return {
                "kind": "analysis",
                "analysis": {
                    "incident_type": "assault",
                    "severity": "medium",
                    "confidence": 0.9,
                    "red_flags": [],
                    "missing_details": [],
                    "summary_en": "Under Penal Code Section 314, this constitutes an offence.",
                },
                "resource_ids": [],
            }

    legal_lookup = LegalInfoLookup(FakeLegalRepository([source_row()]), clock=lambda: NOW)
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(legal_info_tool(legal_lookup))
    settings = Settings(
        _env_file=None,
        app_env="test",
        report_analysis_tools_enabled=True,
        report_tool_legal_info_enabled=True,
    )
    loop = tool_framework.AnalysisToolLoop(
        analyst=FakeToolAnalyst(),
        registry=registry,
        executor=tool_framework.AnalysisToolExecutor(registry, FakeAuditWriter()),
        settings=settings,
        context=AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
        max_steps=3,
        deadline_seconds=30,
    )

    with pytest.raises(tool_framework.AnalysisToolError):
        await loop.analyze(
            english_text="Fictional report text.",
            redacted_source_text="Fictional source text.",
            subject="me",
            time_period="morning",
            reporter_language="en",
        )


def test_query_is_built_only_from_enums_and_never_receives_report_text():
    repository = FakeLegalRepository([source_row()])
    lookup = LegalInfoLookup(repository, clock=lambda: NOW)
    args = LegalInfoArgs(
        incident_type="assault",
        red_flags=["weapon"],
        subject="me",
    )
    categories = build_legal_query(args)
    result = lookup.lookup(
        args,
        AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
    )

    assert "physical_violence" in categories
    assert "weapon" in categories
    assert "self_reporting" in categories
    assert repository.calls == [{"categories": list(categories), "language": "en"}]
    assert "report text sentinel" not in json.dumps(repository.calls)
    assert "english_text" not in repository.calls[0]


def test_legal_lookup_uses_the_final_mapped_policy_not_model_supplied_categories():
    repository = FakeLegalRepository([])
    lookup = LegalInfoLookup(repository, clock=lambda: NOW)
    final_analysis = IncidentAnalysisOutput.model_validate({
        "incident_type": "theft",
        "severity": "high",
        "confidence": 0.9,
        "red_flags": ["threat_to_life"],
        "missing_details": [],
        "summary_en": "A fictional incident was reported.",
    })
    policy = map_final_analysis(final_analysis, "en")

    lookup.lookup(
        LegalInfoArgs(
            incident_type="assault",
            red_flags=["weapon"],
            subject="me",
        ),
        AnalysisToolContext(
            country="lk",
            region_bucket="countrywide",
            language="en",
            lookup_policy=policy,
        ),
    )

    assert repository.calls == [{
        "categories": [*policy.legal_tags, "self_reporting"],
        "language": "en",
    }]


def test_model_cannot_add_report_text_and_invalid_args_do_not_reach_repository():
    repository = FakeLegalRepository([source_row()])
    lookup = LegalInfoLookup(repository, clock=lambda: NOW)
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(legal_info_tool(lookup))
    audit = FakeAuditWriter()
    executor = tool_framework.AnalysisToolExecutor(registry, audit)
    settings = Settings(
        _env_file=None,
        app_env="test",
        report_analysis_tools_enabled=True,
        report_tool_legal_info_enabled=True,
    )

    async def execute():
        return await executor.execute(
            tool_framework.AnalysisToolCall(
                kind="tool_call",
                tool_name="lookup_legal_info",
                arguments={
                    "incident_type": "assault",
                    "red_flags": [],
                    "subject": "me",
                    "report_text": "private report sentinel",
                },
            ),
            context=AnalysisToolContext(
                country="lk",
                region_bucket="countrywide",
                language="en",
            ),
            enabled_tool_names=frozenset({"lookup_legal_info"})
            if settings.report_analysis_tools_enabled and settings.report_tool_legal_info_enabled
            else frozenset(),
        )

    observation = asyncio.run(execute())

    assert observation.status == "rejected"
    assert observation.error_code == "invalid_arguments"
    assert repository.calls == []
    assert len(audit.events) == 1
    assert audit.events[0].validated_arguments is None


def test_valid_tool_call_writes_start_and_terminal_audit_rows_without_report_text():
    repository = FakeLegalRepository([source_row()])
    lookup = LegalInfoLookup(repository, clock=lambda: NOW)
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(legal_info_tool(lookup))
    audit = FakeAuditWriter()
    executor = tool_framework.AnalysisToolExecutor(registry, audit)
    request = tool_framework.AnalysisToolCall(
        kind="tool_call",
        tool_name="lookup_legal_info",
        arguments={
            "incident_type": "assault",
            "red_flags": ["weapon"],
            "subject": "me",
        },
    )

    observation = asyncio.run(executor.execute(
        request,
        context=AnalysisToolContext(
            country="lk",
            region_bucket="countrywide",
            language="en",
        ),
        enabled_tool_names=frozenset({"lookup_legal_info"}),
    ))

    assert observation.status == "success"
    assert [event.status for event in audit.events] == ["started", "success"]
    assert audit.events[0].validated_arguments == {
        "incident_type": "assault",
        "red_flags": ["weapon"],
        "subject": "me",
    }
    assert all("report" not in json.dumps(event.model_dump(mode="json")) for event in audit.events)
    observed = json.dumps(observation.result)
    assert SOURCE_ID in observed
    assert FIXTURE_PASSAGE not in observed
    assert "source_url" not in observed
    assert "citation" not in observed
    backend_results = lookup.take_materialized_results()
    assert backend_results[0].passages[0].passage == FIXTURE_PASSAGE
    assert backend_results[0].passages[0].citation == "Fixture citation, Fixture section 1"


def test_fixed_notice_and_citation_are_required_by_result_schema():
    with pytest.raises(ValidationError):
        LegalInfoToolResult(
            status="found",
            mapped_categories=["reporting_procedure"],
            passages=[{
                "source_id": SOURCE_ID,
                "chunk_id": CHUNK_ID,
                "title": "fixture",
                "source_url": "https://example.invalid",
                "language": "en",
                "version": "fixture",
                "verified_at": NOW.isoformat(),
                "passage": FIXTURE_PASSAGE,
                "relevance_score": 1.0,
            }],
            authorities=[],
            notice={"si": LEGAL_NOTICE_SI, "ta": LEGAL_NOTICE_TA, "en": "invented notice"},
        )


def test_template_is_rejected_and_ingestion_chunks_preserve_provision_citation():
    with pytest.raises(ValueError, match="legal_metadata_invalid"):
        read_metadata(ROOT / "data/legal/sources/source.template.json")

    chunks = chunk_document(
        "# Fictional fixture\n\n"
        "## Fixture section 1\n\n"
        "Fictional first paragraph.\n\n"
        "Fictional second paragraph.\n\n"
        "## Fixture section 2\n\n"
        "Fictional third paragraph."
    )

    assert [citation for citation, _ in chunks] == [
        "Fixture section 1",
        "Fixture section 2",
    ]
    assert all(len(passage) <= 1000 for _, passage in chunks)


def test_import_sql_includes_chunk_citations_and_no_database_connection():
    metadata = source_metadata()
    from app.modules.legal_info.schemas import LegalSourceMetadata

    sql = emit_sql(
        LegalSourceMetadata.model_validate(metadata),
        "# Fixture\n\n## Fixture provision\n\n" + FIXTURE_PASSAGE,
    )

    assert "insert into public.legal_sources" in sql
    assert "insert into public.legal_source_chunks" in sql
    assert "Fixture provision" in sql
    assert FIXTURE_PASSAGE in sql


def test_eval_template_covers_each_incident_language_and_reports_unmeasured():
    cases = load_cases(ROOT / "data/legal/eval/cases.template.json")
    assert len(cases) == 33
    assert all(not case.expected_source_ids for case in cases)
    assert summarize(0, 0, len(cases)) == {
        "status": "not_measured",
        "labeled_cases": 0,
        "total_cases": 33,
        "hits": 0,
        "hit_rate": None,
    }


def test_tool_registry_keeps_legal_lookup_default_off():
    registry = tool_framework.AnalysisToolRegistry()
    registry.register(legal_info_tool(LegalInfoLookup(FakeLegalRepository([]))))
    settings = Settings(_env_file=None, app_env="test")
    assert registry.enabled_tools(
        settings,
        AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
    ) == []


@pytest.mark.asyncio
async def test_job_returns_backend_passage_but_reviewer_never_receives_it():
    legal_lookup = LegalInfoLookup(FakeLegalRepository([source_row()]), clock=lambda: NOW)
    analysis = IncidentAnalysisOutput.model_validate({
        "incident_type": "assault",
        "severity": "low",
        "confidence": 0.8,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "A fictional test incident is reported.",
    })
    observation = AnalysisToolObservation(
        tool_name="lookup_legal_info",
        status="success",
        result=legal_lookup.model_reference(legal_lookup.lookup(
            LegalInfoArgs(incident_type="assault", red_flags=["weapon"], subject="me"),
            AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
        )).model_dump(mode="json"),
    )
    legal_lookup.take_materialized_results()

    class Repository:
        def __init__(self):
            self.completed = False

        def start_report_analysis(self, report_id, country, region):
            return SimpleClaim()

        def get_report_analysis_input(self, report_id, country, region):
            return SimpleNamespace(
                english_text="Fictional report text.",
                redacted_source_text="Fictional source text.",
                subject="me",
                time_period="morning",
                language="en",
            )

        def complete_report_analysis(self, *args, **kwargs):
            self.completed = True

    class SimpleClaim:
        state = "pending"
        generation_token = UUID("00000000-0000-4000-8000-000000000104")

    class Classifier:
        async def classify(self, **kwargs):
            return analysis

    class ToolRunner:
        is_available = True

        def supports_tool(self, name):
            return False

        async def analyze(self, **kwargs):
            full_result = legal_lookup.lookup(
                LegalInfoArgs(incident_type="assault", red_flags=["weapon"], subject="me"),
                AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
            )
            model_result = legal_lookup.model_reference(full_result)
            return AnalysisToolRunResult(
                analysis=analysis,
                resource_ids=[],
                observations=[AnalysisToolObservation(
                    tool_name="lookup_legal_info",
                    status="success",
                    result=model_result.model_dump(mode="json"),
                )],
                emergency_resource_state="not_requested",
            )

    reviewer = MockIncidentAnalysisReviewer([{
        "reason_code": "agree",
        "factor_values": {"weapon_involved": "yes"},
    }])
    repository = Repository()
    job = IncidentAnalysisJob(
        repository,
        Classifier(),
        reviewer,
        MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor("high"),
        model_id="fixture-model",
        tool_runner=ToolRunner(),
        legal_info_lookup=legal_lookup,
        tool_deadline_seconds=5,
    )

    result = await job(
        UUID("00000000-0000-4000-8000-000000000105"),
        "lk",
        "western",
    )

    assert repository.completed is True
    assert result.legal_info[0].passages[0].passage == FIXTURE_PASSAGE
    assert FIXTURE_PASSAGE not in repr(reviewer.calls)
    assert FIXTURE_PASSAGE not in json.dumps(observation.model_dump(mode="json"))
