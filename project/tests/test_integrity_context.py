"""Evidence-bound Groq extraction and independent time/street-light rules."""

import json

import httpx
import pytest
from pydantic import SecretStr

from app.agents.integrity.context import (
    GroqContextAnalyzer, explicit_time_context, needs_street_lighting,
    period_for_clock, validate_extraction, with_explicit_time,
)
from app.shared.schemas.reporting import ReportContextAssessment
from app.core.config import Settings


def extraction(**updates):
    return {"clock_time": None, "period": None, "street_lighting": None,
            "time_evidence": None, "lighting_evidence": None, **updates}


@pytest.mark.parametrize("description,clock,period,lighting", [
    ("A man followed me last night.", None, "night", True),
    ("It happened in the eve.", None, "evening", True),
    ("It happened this evening.", None, "evening", True),
    ("A man followed me in the morning.", None, "morning", False),
    ("It happened yesterday afternoon.", None, "afternoon", False),
    ("It happened late at night.", None, "night", True),
    ("It happened late night.", None, "late_night", True),
    ("I was followed at 7 pm.", "19:00", "evening", True),
    ("I was followed at 9 a.m.", "09:00", "morning", False),
    ("I was followed at 23:15.", "23:15", "night", True),
    ("I was followed at 17:30.", "17:30", "evening", False),
    ("It happened at midnight.", "00:00", "late_night", True),
])
def test_explicit_description_time_survives_missing_model_context(description, clock, period, lighting):
    result = with_explicit_time(ReportContextAssessment(), description)
    assert result.status == "assessed" and result.clock_time == clock and result.period == period
    assert needs_street_lighting(result.clock_time, result.period) is lighting
    assert result.street_lighting is None


@pytest.mark.parametrize("description", [
    "A man followed me.", "It happened at 7.", "It happened at 7 pm or 9 pm.",
    "It happened in the morning or evening.", "It was not at night.",
    "Maybe it was evening.", "I left in the morning and was followed at night.",
    "It happened at 7-9 pm.", "I can't remember if it was night.",
])
def test_fallback_leaves_missing_uncertain_or_multiple_times_for_model_or_reporter(description):
    assert explicit_time_context(description) == ReportContextAssessment()


def test_fallback_preserves_model_time_and_lighting_findings():
    model = ReportContextAssessment(status="assessed", period="morning", street_lighting="dim")
    assert with_explicit_time(model, "A fictional night report.") == model
    lighting = ReportContextAssessment(status="assessed", street_lighting="dim")
    assert with_explicit_time(lighting, "It happened at night.").street_lighting == "dim"


@pytest.mark.parametrize("clock,period,needed", [
    ("17:30", "evening", False), ("18:00", "evening", True), ("23:00", "night", True),
    ("05:00", "morning", True), ("05:59", "morning", True), ("06:00", "morning", False),
    ("14:00", "night", False), (None, "evening", True), (None, "night", True),
    (None, "late_night", True), (None, "morning", False), (None, "afternoon", False), (None, None, False),
])
def test_exact_time_overrides_period_and_boundary_rules(clock, period, needed):
    assert needs_street_lighting(clock, period) is needed


@pytest.mark.parametrize("clock,expected", [("00:00", "late_night"), ("04:59", "late_night"),
    ("05:00", "morning"), ("11:59", "morning"), ("12:00", "afternoon"), ("16:59", "afternoon"),
    ("17:00", "evening"), ("20:59", "evening"), ("21:00", "night")])
def test_existing_period_ranges_are_preserved(clock, expected):
    assert period_for_clock(clock) == expected


@pytest.mark.parametrize("quote,clock", [("5:30 pm that evening", "17:30"), ("2.00 pm", "14:00"),
    ("at 5 am", "05:00"), ("23:15", "23:15"), ("12 am", "00:00"), ("12 pm", "12:00")])
def test_explicit_clock_formats_are_grounded_in_evidence(quote, clock):
    result = validate_extraction(extraction(clock_time=clock, period="night", time_evidence=quote), quote, quote)
    assert result.clock_time == clock and result.period == period_for_clock(clock)
    assert "time_evidence" not in result.model_dump_json()


@pytest.mark.parametrize("condition,quote", [("working", "streetlights were working"),
    ("dim", "street lights were dim"), ("off_or_broken", "streetlights were not working"),
    ("no_streetlights", "there were no streetlights"), ("dim", "the road was poorly lit"),
    ("off_or_broken", "the lights along the street were broken")])
def test_four_streetlight_conditions_keep_no_evidence_text(condition, quote):
    result = validate_extraction(extraction(street_lighting=condition, lighting_evidence=quote), quote, quote)
    assert result.street_lighting == condition
    assert quote not in result.model_dump_json()


def test_night_or_darkness_cannot_manufacture_streetlight_evidence():
    text = "At night it was dark."
    result = validate_extraction(extraction(period="night", time_evidence="At night",
        street_lighting="off_or_broken", lighting_evidence="it was dark"), text, text)
    assert result.period == "night" and result.street_lighting is None


def test_spelled_out_exact_time_uses_model_interpretation_with_explicit_evidence():
    text = "At five thirty that evening."
    result = validate_extraction(extraction(clock_time="17:30", period="evening", time_evidence=text), text, text)
    assert result.clock_time == "17:30" and not needs_street_lighting(result.clock_time, result.period)


@pytest.mark.parametrize("values", [
    extraction(clock_time="14:00", time_evidence="2 am"),
    extraction(period="night", time_evidence="invented quote"),
    extraction(street_lighting="working", lighting_evidence="invented streetlights quote"),
    extraction(clock_time="25:00", time_evidence="25:00"),
])
def test_invalid_or_unsupported_findings_are_rejected(values):
    with pytest.raises(ValueError):
        validate_extraction(values, "2 am", "2 am")


@pytest.mark.asyncio
async def test_provider_only_receives_processed_text_and_returns_metadata():
    source = "At 7 pm the streetlights were broken. Contact [PHONE_1]."
    seen = []
    def respond(request):
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(
            extraction(clock_time="19:00", period="night", time_evidence="7 pm", street_lighting="off_or_broken",
                lighting_evidence="streetlights were broken"))}}]})
    analyzer = GroqContextAnalyzer(Settings(app_env="test", groq_api_key=SecretStr("fictional-key")), transport=httpx.MockTransport(respond))
    result = await analyzer.assess(source, source)
    assert result.status == "assessed" and result.period == "evening"
    assert result.street_lighting == "off_or_broken"
    assert "[PHONE_1]" in seen[0]["messages"][1]["content"]
    assert "streetlights were broken" not in result.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize("response", [httpx.Response(503), httpx.Response(200, json={"choices": []})])
async def test_provider_failure_returns_no_guessed_values(response):
    analyzer = GroqContextAnalyzer(Settings(app_env="test", groq_api_key=SecretStr("fictional-key")),
        transport=httpx.MockTransport(lambda request: response))
    result = await analyzer.assess("A fictional report.", "A fictional report.")
    assert result.status == "unavailable"
    assert result.period is None and result.clock_time is None and result.street_lighting is None
