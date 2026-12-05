"""Integration, escalation, privacy, failure-drill, and multilingual tests for both analysis tools."""

import asyncio
import json
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.agents.incident_analysis.guidance import ReportGuidanceService
from app.agents.incident_analysis.job import IncidentAnalysisJob, _merge_tool_red_flags
from app.agents.incident_analysis.resource_lookup_mapping import (
    map_final_analysis,
    should_run_resource_lookups,
)
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput
from app.agents.incident_analysis.tool_framework import (
    AnalysisToolContext,
    AnalysisToolExecutor,
    AnalysisToolLoop,
    AnalysisToolRegistry,
)
from app.agents.orchestrator.rules import escalation_decision
from app.core.auth import CurrentUser, require_role
from app.core.config import Settings
from app.modules.legal_info.repository import LegalInfoRepository, LegalRepositoryError
from app.modules.legal_info.schemas import LEGAL_NOTICE_EN, LEGAL_NOTICE_SI, LEGAL_NOTICE_TA
from app.modules.legal_info.service import LegalInfoLookup, legal_info_tool
from app.modules.reports import router as reports_router
from app.modules.reports.analysis_review import (
    MockIncidentAnalysisReviewer,
    MockIncidentAnalysisReviser,
)
from app.modules.reports.provider_tools import ProviderAdapterError
from app.modules.reports.repository import ReportGuidanceInputs, ReportScope
from app.modules.support_resources.repository import SupportResourceRepository
from app.modules.support_resources.repository import SupportResourceRepositoryError
from app.modules.support_resources.service import SupportResourceLookup, support_resource_tool
from severity_support import default_severity_assessor, severity_result

NOW = datetime.now(timezone.utc)
ROOT = Path(__file__).resolve().parents[1]
REPORT_ID = UUID("00000000-0000-4000-8000-000000000501")
GEN_TOKEN = UUID("00000000-0000-4000-8000-000000000502")
RESOURCE_ID = "00000000-0000-4000-8000-000000000503"
SOURCE_ID = "00000000-0000-4000-8000-000000000504"
CHUNK_ID = "00000000-0000-4000-8000-000000000505"
FIXTURE_PASSAGE = "Fictional verified passage for integration tests."


def _support_row(**updates):
    row = {
        "resource_id": RESOURCE_ID,
        "country": "lk",
        "category": "helpline",
        "name_si": "සිංහල උපකාරක සේවාව",
        "name_ta": "தமிழ் உதவி சேவை",
        "name_en": "Fictional Helpline",
        "contact_details": {"phones": ["0110000000"]},
        "languages_supported": ["si", "ta", "en"],
        "districts_served": SupportResourceRepository.countrywide_districts(),
        "hours": "24/7",
        "hours_language": "en",
        "source_url": "https://example.invalid/support",
        "verified_by": "fictional curator",
        "verified_at": (NOW - timedelta(days=1)).isoformat(),
        "reverify_by": (NOW + timedelta(days=30)).isoformat(),
        "active": True,
    }
    return {**row, **updates}


def _legal_row(language="en", **updates):
    source_id = updates.pop("source_id", SOURCE_ID)
    chunk_id = updates.pop("chunk_id", CHUNK_ID)
    title = updates.pop("title", "Fictional legal source")
    citation = updates.pop("citation", "Fixture Act")
    metadata = {
        "source_id": source_id,
        "title": title,
        "jurisdiction": "LK",
        "citation": citation,
        "source_url": "https://example.invalid/legal",
        "language": language,
        "version": "1.0",
        "version_date": "2020-01-01",
        "retrieved_at": (NOW - timedelta(days=5)).isoformat(),
        "verified_by": "fictional reviewer",
        "verified_at": (NOW - timedelta(days=1)).isoformat(),
        "reverify_by": (NOW + timedelta(days=30)).isoformat(),
        "active": True,
        "legal_categories": ["physical_violence", "reporting_procedure"],
        "incident_types": ["assault"],
        "red_flags": ["in_danger_now"],
        "subjects": ["me"],
        "authority_types": ["helpline"] if False else ["police"],
    }
    return {
        "chunk_id": chunk_id,
        "source_id": source_id,
        "source_title": metadata["title"],
        "source_citation": metadata["citation"],
        "source_url": metadata["source_url"],
        "language": language,
        "source_version": metadata["version"],
        "source_version_date": metadata["version_date"],
        "source_verified_at": metadata["verified_at"],
        "provision_citation": "Section 1",
        "passage": FIXTURE_PASSAGE,
        "legal_categories": metadata["legal_categories"],
        "incident_types": metadata["incident_types"],
        "red_flags": metadata["red_flags"],
        "subjects": metadata["subjects"],
        "legal_sources": metadata,
        **updates,
    }


class _FakeSupportRepo:
    countrywide_districts = staticmethod(SupportResourceRepository.countrywide_districts)

    def __init__(self, rows=None, *, error=None, delay=0.0):
        self.rows = rows if rows is not None else []
        self.error = error
        self.delay = delay
        self.calls = []

    def find_verified(self, *, categories):
        self.calls.append(("find_verified", list(categories)))
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return [r for r in self.rows if r["category"] in categories]

    def find_verified_by_ids(self, *, resource_ids):
        self.calls.append(("find_verified_by_ids", list(resource_ids)))
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return [r for r in self.rows if str(r["resource_id"]) in resource_ids]


class _FakeLegalRepo:
    def __init__(self, rows=None, *, error=None, delay=0.0):
        self.rows = rows if rows is not None else []
        self.error = error
        self.delay = delay
        self.calls = []

    def find_candidates(self, *, categories, language):
        self.calls.append(("find_candidates", list(categories), language))
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return [r for r in self.rows if r["language"] == language]

    def find_verified_by_source_ids(self, *, source_ids, language):
        self.calls.append(("find_verified_by_source_ids", list(source_ids), language))
        if self.delay:
            time.sleep(self.delay)
        if self.error:
            raise self.error
        return [r for r in self.rows if r["source_id"] in source_ids and r["language"] == language]


class _FakeAudit:
    def __init__(self):
        self.events = []

    async def append(self, event):
        self.events.append(event)


class _CapturedLogger:
    def __init__(self):
        self.messages = []

    def info(self, msg, *args):
        self.messages.append(msg % args if args else msg)

    def warning(self, msg, *args):
        self.messages.append(msg % args if args else msg)

    @property
    def text(self):
        return "\n".join(self.messages)


class _FakeAnalysisRepo:
    def __init__(self, report_input, *, ref_save_error=None):
        self.report_input = report_input
        self.ref_save_error = ref_save_error
        self.completed = []
        self.saved_refs = []
        self.failed = []

    def start_report_analysis(self, report_id, country, region):
        return SimpleNamespace(state="pending", generation_token=GEN_TOKEN)

    def get_report_analysis_input(self, report_id, country, region):
        return self.report_input

    def complete_report_analysis(self, *args, **kwargs):
        self.completed.append((args, kwargs))
        return {"escalated": kwargs["escalate"]}

    def save_report_analysis_references(self, *args, **kwargs):
        if self.ref_save_error:
            raise self.ref_save_error
        self.saved_refs.append((args, kwargs))
        return {"saved": True}

    def fail_report_analysis(self, *args):
        self.failed.append(args)


def _baseline(**overrides):
    return IncidentAnalysisOutput.model_validate({
        "incident_type": "assault",
        "severity": "low",
        "confidence": 0.85,
        "red_flags": [],
        "missing_details": [],
        "summary_en": "A fictional incident was reported.",
        **overrides,
    })


def _make_tool_loop(support_lookup, legal_lookup, analyst, audit):
    registry = AnalysisToolRegistry()
    registry.register(support_resource_tool(support_lookup))
    registry.register(legal_info_tool(legal_lookup))
    settings = Settings(
        _env_file=None,
        app_env="test",
        report_analysis_tools_enabled=True,
        report_tool_support_resources_enabled=True,
        report_tool_legal_info_enabled=True,
    )
    return AnalysisToolLoop(
        analyst=analyst,
        registry=registry,
        executor=AnalysisToolExecutor(registry, audit),
        settings=settings,
        context=AnalysisToolContext(country="lk", region_bucket="countrywide", language="en"),
        max_steps=3,
        deadline_seconds=30,
    )


# 1. Migration 011 + officer_case_summaries identity exclusion
def test_migration_011_and_officer_case_summaries_contain_no_identity_data():
    sql_006 = (ROOT / "app/db/migrations/006_incident_analysis.sql").read_text(encoding="utf-8")
    sql_011 = (ROOT / "app/db/migrations/011_analysis_referrals.sql").read_text(encoding="utf-8")
    assert "referral_categories" in sql_011
    assert "referral_resource_ids" in sql_011
    assert "legal_source_ids" in sql_011
    assert "save_report_analysis_references" in sql_011
    view_section = sql_006.split("create view public.officer_case_summaries")[1].split("do $$")[0]
    for forbidden in ("user_id", "owner_hash", "reporter_identities", "nic", "email", "english_text", "redacted_source_text"):
        assert forbidden not in view_section.lower()


# 2. Computed-on-request reporter guidance + route
def test_guidance_route_computes_localized_verified_guidance_with_notice(monkeypatch):
    support_repo = _FakeSupportRepo([_support_row(category="police")])
    legal_repo = _FakeLegalRepo([_legal_row(language="si")])
    guidance_service = ReportGuidanceService(support_repo, legal_repo, clock=lambda: NOW)

    class _FakeReportRepo:
        def get_owned_report_scope(self, report_id):
            return ReportScope(country="lk", region="western")

        def get_report_guidance_inputs(self, scope, report_id):
            return ReportGuidanceInputs(
                analysis_state="completed",
                language="si_en",
                referral_categories=["police"],
                referral_resource_ids=[RESOURCE_ID],
                legal_source_ids=[SOURCE_ID],
            )

    app = FastAPI()
    app.include_router(reports_router.router)
    monkeypatch.setenv("APP_ENV", "dev")
    monkeypatch.setattr(reports_router, "build_report_repository", lambda user: _FakeReportRepo())
    monkeypatch.setattr(reports_router, "build_guidance_service", lambda: guidance_service)

    client = TestClient(app)
    res = client.get(
        f"/reports/{REPORT_ID}/guidance",
        headers={
            "X-Dev-Role": "traveller",
            "X-Dev-User-Id": "00000000-0000-4000-8000-000000000999",
        },
    )
    assert res.status_code == 200
    assert res.headers.get("cache-control") == "no-store"
    body = res.json()
    assert body["status"] == "ready"
    assert body["language"] == "si"
    assert body["localized_notice"] == LEGAL_NOTICE_SI
    assert body["notice"] == {"si": LEGAL_NOTICE_SI, "ta": LEGAL_NOTICE_TA, "en": LEGAL_NOTICE_EN}
    assert body["resources"][0]["resource_id"] == RESOURCE_ID
    assert body["resources"][0]["display_language"] == "si"
    assert body["legal_passages"][0]["passage"] == FIXTURE_PASSAGE


# 3. Optional tool analysis can contribute red flags, but never severity
@pytest.mark.parametrize("baseline_sev", ["unknown", "low", "medium", "high"])
@pytest.mark.parametrize("tool_sev", ["unknown", "low", "medium", "high"])
def test_tool_analysis_cannot_change_severity(baseline_sev, tool_sev):
    base = _baseline(severity=baseline_sev)
    proposed = _baseline(severity=tool_sev, red_flags=["weapon"] if tool_sev == "high" else [])
    merged = _merge_tool_red_flags(base, proposed)
    assert merged.severity == baseline_sev
    escalate, priority, reason, final_sev = escalation_decision(merged)
    assert final_sev == baseline_sev
    if "weapon" in merged.red_flags:
        assert escalate is True and priority == "high"


# 5. End-to-end anonymous vs identity-shared identical tool behavior & zero leakage
@pytest.mark.asyncio
async def test_anonymous_and_identity_shared_produce_identical_tool_inputs_and_zero_leakage():
    secret_text = "PRIVATE_TEXT_SENTINEL 0771234567"
    secret_identity = "jane.doe@example.invalid"

    async def run_for_consent(share_identity: bool):
        support_repo = _FakeSupportRepo([_support_row(category="police")])
        legal_repo = _FakeLegalRepo([_legal_row(language="en")])
        support_lookup = SupportResourceLookup(support_repo, clock=lambda: NOW)
        legal_lookup = LegalInfoLookup(legal_repo, support_resource_lookup=support_lookup, clock=lambda: NOW)
        audit = _FakeAudit()
        logger = _CapturedLogger()

        class _Analyst:
            def __init__(self):
                self.step = 0

            async def respond(self, **kwargs):
                self.step += 1
                if self.step == 1:
                    return {
                        "kind": "tool_call",
                        "tool_name": "lookup_legal_info",
                        "arguments": {"incident_type": "assault", "red_flags": [], "subject": "me"},
                    }
                return {
                    "kind": "analysis",
                    "analysis": _baseline(severity="medium").model_dump(),
                    "resource_ids": [],
                }

        loop = _make_tool_loop(support_lookup, legal_lookup, _Analyst(), audit)
        repo = _FakeAnalysisRepo(SimpleNamespace(
            english_text=secret_text,
            redacted_source_text="Redacted fixture text.",
            subject="me",
            time_period="night",
            language="en",
            share_identity=share_identity,
            reporter_email=secret_identity,
        ))
        job = IncidentAnalysisJob(
            repo,
            classifier=SimpleNamespace(classify=lambda **kw: asyncio.sleep(0, result=_baseline())),
            reviewer=MockIncidentAnalysisReviewer([{
                "reason_code": "agree", "factor_values": {"physical_contact": "no"},
            }]),
            reviser=MockIncidentAnalysisReviser(),
            severity_assessor=default_severity_assessor(),
            model_id="fixture-model",
            tool_runner=loop,
            support_resource_lookup=support_lookup,
            legal_info_lookup=legal_lookup,
            logger=logger,
        )
        res = await job(REPORT_ID, "lk", "western")
        return res, support_repo.calls, legal_repo.calls, audit.events, logger.text, repo.saved_refs

    anon = await run_for_consent(False)
    shared = await run_for_consent(True)
    assert anon[1] == shared[1]
    assert anon[2] == shared[2]
    assert anon[0].legal_info[0].passages[0].source_id == SOURCE_ID
    assert anon[5] == shared[5]
    for blob in (
        json.dumps(anon[1]),
        json.dumps(anon[2]),
        json.dumps([e.model_dump(mode="json") for e in anon[3]]),
        anon[4],
    ):
        assert secret_text not in blob
        assert secret_identity not in blob


# 6. Failure drills: timeout, DB error, empty resource, empty legal, provider outage -> no report dropped
@pytest.mark.parametrize("mode", ["timeout", "db_error", "empty_resources", "empty_legal", "provider_outage", "ref_save_error"])
@pytest.mark.asyncio
async def test_failure_drills_never_drop_report(mode):
    support_rows = [] if mode == "empty_resources" else [_support_row(category="helpline")]
    legal_rows = [] if mode == "empty_legal" else [_legal_row(language="en")]
    support_repo = _FakeSupportRepo(support_rows)
    legal_repo = _FakeLegalRepo(legal_rows, error=LegalRepositoryError() if mode == "db_error" else None)
    support_lookup = SupportResourceLookup(support_repo, clock=lambda: NOW)
    legal_lookup = LegalInfoLookup(legal_repo, support_resource_lookup=support_lookup, clock=lambda: NOW)
    audit = _FakeAudit()

    class _DrillAnalyst:
        async def respond(self, **kwargs):
            if mode == "timeout":
                await asyncio.sleep(2)
            if mode == "provider_outage":
                raise ProviderAdapterError("INCIDENT_ANALYSIS_TOOL_FAILED")
            if mode in {"db_error", "empty_legal"}:
                return {
                    "kind": "tool_call",
                    "tool_name": "lookup_legal_info",
                    "arguments": {"incident_type": "assault", "red_flags": [], "subject": "me"},
                }
            return {
                "kind": "analysis",
                "analysis": _baseline().model_dump(),
                "resource_ids": [],
            }

    loop = _make_tool_loop(support_lookup, legal_lookup, _DrillAnalyst(), audit)
    if mode == "timeout":
        loop._deadline_seconds = 0.01

    repo = _FakeAnalysisRepo(
        SimpleNamespace(
            english_text="Fictional incident.",
            redacted_source_text="Fictional incident.",
            subject="me",
            time_period="morning",
            language="en",
        ),
        ref_save_error=RuntimeError("db down") if mode == "ref_save_error" else None,
    )
    job = IncidentAnalysisJob(
        repo,
        classifier=SimpleNamespace(classify=lambda **kw: asyncio.sleep(0, result=_baseline())),
        reviewer=MockIncidentAnalysisReviewer([{
            "reason_code": "agree", "factor_values": {"physical_contact": "no"},
        }]),
        reviser=MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor(),
        model_id="fixture-model",
        tool_runner=loop,
        support_resource_lookup=support_lookup,
        legal_info_lookup=legal_lookup,
    )
    result = await job(REPORT_ID, "lk", "western")
    assert result is not None
    assert len(repo.completed) == 1
    assert repo.failed == []


# 7. Multilingual check: en/si/ta/romanized/mixed + vague/empty-ish/abusive/emergency (tools ON vs OFF)
@pytest.mark.parametrize("lang,text,red_flags", [
    ("en", "Someone followed me near the station.", []),
    ("si", "දුම්රිය ස්ථානය අසලදී කෙනෙක් මා පසුපස ආවා.", []),
    ("ta", "ரயில் நிலையம் அருகே ஒருவர் என்னை பின்தொடர்ந்தார்.", []),
    ("si_en", "Mage passata kenek awa station eka langadi.", []),
    ("ta_en", "Ennai oruthar station pakkam follow pannanga.", []),
    ("en", "...", []),
    ("en", "Vague uneasy feeling.", []),
    ("en", "Abusive shouting at the bus stop.", []),
    ("en", "He has a knife and is threatening me right now.", ["in_danger_now"]),
])
@pytest.mark.parametrize("tools_on", [False, True])
@pytest.mark.asyncio
async def test_multilingual_and_edge_cases_tools_on_vs_off(lang, text, red_flags, tools_on):
    support_repo = _FakeSupportRepo([
        _support_row(category="helpline", resource_id="00000000-0000-4000-8000-000000000503"),
        _support_row(category="police", resource_id="00000000-0000-4000-8000-000000000506"),
        _support_row(category="medical", resource_id="00000000-0000-4000-8000-000000000507"),
    ])
    legal_repo = _FakeLegalRepo([_legal_row(language="si"), _legal_row(language="ta"), _legal_row(language="en")])
    support_lookup = SupportResourceLookup(support_repo, clock=lambda: NOW)
    legal_lookup = LegalInfoLookup(legal_repo, support_resource_lookup=support_lookup, clock=lambda: NOW)
    audit = _FakeAudit()

    class _NoCallAnalyst:
        async def respond(self, **kwargs):
            return {
                "kind": "analysis",
                "analysis": _baseline(red_flags=red_flags).model_dump(),
                "resource_ids": [],
            }

    tool_runner = _make_tool_loop(support_lookup, legal_lookup, _NoCallAnalyst(), audit) if tools_on else None
    repo = _FakeAnalysisRepo(SimpleNamespace(
        english_text=text,
        redacted_source_text=text,
        subject="me",
        time_period="evening",
        language=lang,
    ))
    job = IncidentAnalysisJob(
        repo,
        classifier=SimpleNamespace(classify=lambda **kw: asyncio.sleep(0, result=_baseline(red_flags=red_flags))),
        reviewer=MockIncidentAnalysisReviewer([{
            "reason_code": "agree", "factor_values": {"physical_contact": "no"},
        }]),
        reviser=MockIncidentAnalysisReviser(),
        severity_assessor=default_severity_assessor(),
        model_id="fixture-model",
        tool_runner=tool_runner,
        support_resource_lookup=support_lookup,
        legal_info_lookup=legal_lookup,
    )
    res = await job(REPORT_ID, "lk", "western")
    assert len(repo.completed) == 1
    if not tools_on:
        assert res.emergency_state == "not_requested"
        assert res.resources == []
        assert res.legal_info == []
    elif "in_danger_now" in red_flags:
        assert res.emergency_state == "ready"
        assert len(res.resources) == 3
    else:
        assert res.emergency_state == "not_requested"


class _FinalAnalyst:
    def __init__(self, analysis):
        self.analysis = analysis

    async def respond(self, **kwargs):
        return {
            "kind": "analysis",
            "analysis": self.analysis.model_dump(),
            "resource_ids": [],
        }


def _deterministic_job(
    analysis,
    support_rows,
    legal_rows,
    *,
    support_error=None,
    legal_error=None,
    analyst=None,
    support_delay=0.0,
    legal_delay=0.0,
    deterministic_lookup_timeout_seconds=None,
    reviewer=None,
    reviser=None,
    severity_assessor=None,
    text="Fictional incident text.",
):
    support_repo = _FakeSupportRepo(support_rows, error=support_error, delay=support_delay)
    legal_repo = _FakeLegalRepo(legal_rows, error=legal_error, delay=legal_delay)
    support_lookup = SupportResourceLookup(support_repo, clock=lambda: NOW)
    legal_lookup = LegalInfoLookup(
        legal_repo,
        support_resource_lookup=support_lookup,
        clock=lambda: NOW,
    )
    loop = _make_tool_loop(
        support_lookup,
        legal_lookup,
        analyst or _FinalAnalyst(analysis),
        _FakeAudit(),
    )
    repo = _FakeAnalysisRepo(SimpleNamespace(
        english_text=text,
        redacted_source_text=text,
        subject="me",
        time_period="morning",
        language="en",
    ))
    job = IncidentAnalysisJob(
        repo,
        classifier=SimpleNamespace(classify=lambda **kw: asyncio.sleep(0, result=analysis)),
        reviewer=reviewer or MockIncidentAnalysisReviewer([{
            "reason_code": "agree", "factor_values": {"physical_contact": "no"},
        }]),
        reviser=reviser or MockIncidentAnalysisReviser(),
        severity_assessor=severity_assessor or default_severity_assessor(analysis.severity),
        model_id="fixture-model",
        tool_runner=loop,
        support_resource_lookup=support_lookup,
        legal_info_lookup=legal_lookup,
        **(
            {}
            if deterministic_lookup_timeout_seconds is None
            else {
                "deterministic_lookup_timeout_seconds": (
                    deterministic_lookup_timeout_seconds
                )
            }
        ),
    )
    return job, repo, support_repo, legal_repo


@pytest.mark.asyncio
async def test_deterministic_lookups_save_referral_ids_without_model_tool_calls():
    job, repo, support_repo, legal_repo = _deterministic_job(
        _baseline(),
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
    )

    result = await job(REPORT_ID, "lk", "western")

    assert result is not None
    assert len(repo.completed) == 1
    assert repo.failed == []
    assert len(repo.saved_refs) == 1
    _, saved = repo.saved_refs[0]
    assert RESOURCE_ID in saved["referral_resource_ids"]
    assert SOURCE_ID in saved["legal_source_ids"]
    assert "helpline" in saved["referral_categories"]
    assert "police" in saved["referral_categories"]
    assert support_repo.calls
    assert legal_repo.calls


@pytest.mark.asyncio
async def test_deterministic_lookups_are_skipped_when_the_model_called_the_same_tools():
    class _ToolCallingAnalyst:
        def __init__(self):
            self.step = 0

        async def respond(self, **kwargs):
            self.step += 1
            if self.step == 1:
                return {
                    "kind": "tool_call",
                    "tool_name": "lookup_support_resources",
                    "arguments": {"category": "helpline"},
                }
            if self.step == 2:
                return {
                    "kind": "tool_call",
                    "tool_name": "lookup_legal_info",
                    "arguments": {
                        "incident_type": "assault",
                        "red_flags": [],
                        "subject": "me",
                    },
                }
            return {
                "kind": "analysis",
                "analysis": _baseline().model_dump(),
                "resource_ids": [RESOURCE_ID],
            }

    job, repo, support_repo, legal_repo = _deterministic_job(
        _baseline(),
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
        analyst=_ToolCallingAnalyst(),
    )

    result = await job(REPORT_ID, "lk", "western")

    assert result is not None
    assert len(repo.completed) == 1
    queried_categories = {
        category
        for name, categories in support_repo.calls
        if name == "find_verified"
        for category in categories
    }
    # counseling is only queried by the deterministic pass, never by the legal tool.
    assert "counseling" not in queried_categories
    assert len([
        call for call in legal_repo.calls if call[0] == "find_candidates"
    ]) == 1


@pytest.mark.asyncio
async def test_deterministic_lookups_are_skipped_for_garbage():
    job, repo, support_repo, legal_repo = _deterministic_job(
        _baseline(incident_type="garbage", confidence=0.9),
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
        # Garbage is honored only for text that is plainly noise.
        text="asdfgh qwerty zxcvb",
    )

    result = await job(REPORT_ID, "lk", "western")

    assert result is not None
    assert len(repo.completed) == 1
    assert repo.saved_refs == []
    assert support_repo.calls == []
    assert legal_repo.calls == []
    _, completed = repo.completed[0]
    assert completed["escalate"] is False


@pytest.mark.asyncio
async def test_unknown_below_confidence_gate_skips_model_and_deterministic_lookups():
    analysis = _baseline(incident_type="unknown", confidence=0.49)
    job, repo, support_repo, legal_repo = _deterministic_job(
        analysis,
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
    )

    await job(REPORT_ID, "lk", "western")

    assert len(repo.completed) == 1
    assert support_repo.calls == []
    assert legal_repo.calls == []
    assert repo.saved_refs == []


@pytest.mark.asyncio
async def test_revised_final_severity_drives_model_and_deterministic_lookup_policy():
    initial = _baseline(severity="low")
    analyst = _FinalAnalyst(initial)
    analyst.policies = []
    respond = analyst.respond

    async def capture_policy(**kwargs):
        analyst.policies.append(kwargs["analyst_input"].lookup_policy)
        return await respond(**kwargs)

    analyst.respond = capture_policy
    reviewer = MockIncidentAnalysisReviewer([
        {"reason_code": "severity_too_low", "factor_values": {"weapon_involved": "yes"}},
        {"reason_code": "agree", "factor_values": {"physical_contact": "yes"}},
    ])
    reviser = MockIncidentAnalysisReviser([
        severity_result("high", factor_values={"weapon_involved": "yes"}),
    ])
    job, repo, support_repo, legal_repo = _deterministic_job(
        initial,
        [_support_row(category="helpline")],
        [],
        analyst=analyst,
        reviewer=reviewer,
        reviser=reviser,
        severity_assessor=default_severity_assessor(
            "low",
            factor_values={"physical_contact": "yes"},
        ),
    )

    await job(REPORT_ID, "lk", "western")

    policy = analyst.policies[0]
    assert policy.severity == "high"
    assert policy.prioritize_emergency is True
    assert policy.support_categories[:3] == ["helpline", "police", "medical"]
    assert [query[1][0] for query in support_repo.calls] == [
        "helpline",
        "police",
        "medical",
    ]
    expected_policy = map_final_analysis(
        _baseline(severity="high"),
        "en",
    )
    assert legal_repo.calls[0][1] == [
        *expected_policy.legal_tags,
        "self_reporting",
    ]
    assert repo.completed[0][0][4].severity == "high"


@pytest.mark.asyncio
async def test_deterministic_lookup_failure_does_not_fail_analysis():
    job, repo, _, _ = _deterministic_job(
        _baseline(),
        [],
        [],
        support_error=RuntimeError("support database unavailable"),
        legal_error=LegalRepositoryError(),
    )

    result = await job(REPORT_ID, "lk", "western")

    assert result is not None
    assert len(repo.completed) == 1
    assert repo.failed == []


@pytest.mark.asyncio
async def test_deterministic_lookups_do_not_change_escalation():
    analysis = _baseline(severity="low", red_flags=[])
    expected = escalation_decision(analysis)
    job, repo, _, _ = _deterministic_job(
        analysis,
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
    )

    await job(REPORT_ID, "lk", "western")

    args, completed = repo.completed[0]
    assert completed["escalate"] == expected[0]
    assert completed["priority"] == expected[1]
    assert completed["reason"] == expected[2]
    assert args[4].severity == expected[3]


def test_deterministic_lookup_timeout_defaults_and_reads_environment(monkeypatch):
    monkeypatch.delenv(
        "REPORT_ANALYSIS_DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS",
        raising=False,
    )
    settings = Settings(_env_file=None, app_env="test")
    assert settings.report_analysis_deterministic_lookup_timeout_seconds == 10

    monkeypatch.setenv(
        "REPORT_ANALYSIS_DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS",
        "7.5",
    )
    overridden = Settings(_env_file=None, app_env="test")
    assert overridden.report_analysis_deterministic_lookup_timeout_seconds == 7.5


def test_guidance_result_limits_are_configurable():
    settings = Settings(
        _env_file=None,
        app_env="test",
        report_guidance_resource_limit=2,
        report_guidance_legal_passage_limit=4,
    )

    assert settings.report_guidance_resource_limit == 2
    assert settings.report_guidance_legal_passage_limit == 4


@pytest.mark.asyncio
async def test_deterministic_lookup_timeout_is_configurable():
    job, repo, _, _ = _deterministic_job(
        _baseline(),
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
        support_delay=1.0,
        legal_delay=1.0,
        deterministic_lookup_timeout_seconds=0.05,
    )

    started = time.perf_counter()
    result = await job(REPORT_ID, "lk", "western")
    elapsed = time.perf_counter() - started

    assert result is not None
    # The default 10 s deadline would wait for the 1 s fakes.
    assert elapsed < 0.9
    assert len(repo.completed) == 1
    assert repo.failed == []


@pytest.mark.asyncio
async def test_deterministic_lookup_timeout_falls_back_safely_and_keeps_escalation():
    analysis = _baseline(severity="low", red_flags=[])
    expected = escalation_decision(analysis)
    job, repo, _, _ = _deterministic_job(
        analysis,
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
        support_delay=0.5,
        legal_delay=0.5,
        deterministic_lookup_timeout_seconds=0.05,
    )

    result = await job(REPORT_ID, "lk", "western")

    assert result is not None
    assert result.resources == []
    assert result.legal_info == []
    assert len(repo.completed) == 1
    assert repo.failed == []
    args, completed = repo.completed[0]
    assert completed["escalate"] == expected[0]
    assert completed["priority"] == expected[1]
    assert completed["reason"] == expected[2]
    assert args[4].severity == expected[3]
    assert args[4].referral_resource_ids == []
    assert args[4].legal_source_ids == []


@pytest.mark.asyncio
async def test_deterministic_lookups_run_concurrently():
    job, repo, _, _ = _deterministic_job(
        _baseline(),
        [_support_row(category="helpline")],
        [_legal_row(language="en")],
        support_delay=0.4,
        legal_delay=0.4,
        deterministic_lookup_timeout_seconds=5.0,
    )

    started = time.perf_counter()
    await job(REPORT_ID, "lk", "western")
    elapsed = time.perf_counter() - started

    assert len(repo.completed) == 1
    # Sequential execution needs at least 0.4 s * 4; gather overlaps them.
    assert elapsed < 1.4


def test_guidance_status_matches_backend_contract_for_pending_completed_empty_and_failed():
    service = ReportGuidanceService(
        _FakeSupportRepo([]),
        _FakeLegalRepo([]),
        clock=lambda: NOW,
    )
    base = {
        "language": "en",
        "referral_categories": [],
        "referral_resource_ids": [],
        "legal_source_ids": [],
    }

    assert service.build_guidance(
        ReportGuidanceInputs(analysis_state="pending", **base),
    ).status == "pending"
    assert service.build_guidance(
        ReportGuidanceInputs(analysis_state="completed", **base),
    ).status == "unavailable"
    assert service.build_guidance(
        ReportGuidanceInputs(analysis_state="failed", **base),
    ).status == "unavailable"


def test_guidance_distinguishes_lookup_failure_from_empty_matches():
    inputs = ReportGuidanceInputs(
        analysis_state="completed",
        incident_type="assault",
        language="en",
        referral_categories=["helpline"],
        referral_resource_ids=[RESOURCE_ID],
        legal_source_ids=[SOURCE_ID],
    )
    empty = ReportGuidanceService(
        _FakeSupportRepo([]),
        _FakeLegalRepo([]),
        clock=lambda: NOW,
    ).build_guidance(inputs)
    failed = ReportGuidanceService(
        _FakeSupportRepo(error=SupportResourceRepositoryError()),
        _FakeLegalRepo(error=LegalRepositoryError()),
        clock=lambda: NOW,
    ).build_guidance(inputs)

    assert empty.status == "unavailable"
    assert empty.reason_codes == []
    assert failed.status == "lookup_failed"
    assert failed.reason_codes == [
        "support_lookup_failed",
        "legal_lookup_failed",
    ]


def test_garbage_guidance_is_unavailable_without_consulting_stored_ids():
    support_repo = _FakeSupportRepo([_support_row()])
    legal_repo = _FakeLegalRepo([_legal_row()])
    result = ReportGuidanceService(
        support_repo,
        legal_repo,
        clock=lambda: NOW,
    ).build_guidance(ReportGuidanceInputs(
        analysis_state="completed",
        incident_type="garbage",
        language="en",
        referral_categories=["helpline"],
        referral_resource_ids=[RESOURCE_ID],
        legal_source_ids=[SOURCE_ID],
    ))

    assert result.status == "unavailable"
    assert result.resources == []
    assert result.legal_passages == []
    assert support_repo.calls == []
    assert legal_repo.calls == []


def test_guidance_caps_and_preserves_persisted_resource_order():
    second_id = "00000000-0000-4000-8000-000000000506"
    service = ReportGuidanceService(
        _FakeSupportRepo([
            _support_row(category="police", resource_id=second_id),
            _support_row(category="helpline", resource_id=RESOURCE_ID),
        ]),
        _FakeLegalRepo([]),
        clock=lambda: NOW,
        resource_limit=1,
    )

    result = service.build_guidance(ReportGuidanceInputs(
        analysis_state="completed",
        incident_type="assault",
        language="en",
        referral_categories=["helpline", "police"],
        referral_resource_ids=[RESOURCE_ID, second_id],
        legal_source_ids=[],
    ))

    assert [str(card.resource_id) for card in result.resources] == [RESOURCE_ID]


def test_guidance_preserves_legal_demo_marker_from_source_metadata():
    service = ReportGuidanceService(
        _FakeSupportRepo([]),
        _FakeLegalRepo([_legal_row(title="DEMO legal source")]),
        clock=lambda: NOW,
    )

    result = service.build_guidance(ReportGuidanceInputs(
        analysis_state="completed",
        incident_type="assault",
        language="en",
        referral_categories=[],
        referral_resource_ids=[],
        legal_source_ids=[SOURCE_ID],
    ))

    assert len(result.legal_passages) == 1
    assert result.legal_passages[0].demo is True


def test_guidance_caps_legal_passages_and_preserves_source_id_order():
    second_source_id = "00000000-0000-4000-8000-000000000506"
    service = ReportGuidanceService(
        _FakeSupportRepo([]),
        _FakeLegalRepo([
            _legal_row(
                source_id=second_source_id,
                chunk_id="00000000-0000-4000-8000-000000000507",
            ),
            _legal_row(),
        ]),
        clock=lambda: NOW,
        legal_passage_limit=1,
    )

    result = service.build_guidance(ReportGuidanceInputs(
        analysis_state="completed",
        incident_type="assault",
        language="en",
        referral_categories=[],
        referral_resource_ids=[],
        legal_source_ids=[SOURCE_ID, second_source_id],
    ))

    assert [passage.source_id for passage in result.legal_passages] == [SOURCE_ID]
