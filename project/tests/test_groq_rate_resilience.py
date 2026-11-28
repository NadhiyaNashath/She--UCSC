import asyncio

import httpx
import pytest

from app.agents.incident_analysis.severity_assessor import GroqSeverityAssessor
from app.core.config import Settings
from app.modules.reports.analysis_review import (
    GroqIncidentAnalysisReviewer,
    GroqIncidentAnalysisReviser,
)
from app.modules.reports.provider_tools import (
    AsyncTokenBucket,
    GroqIncidentAnalysisClassifier,
    ProviderAdapterError,
    _GroqTool,
    collect_groq_call_telemetry,
)


def _settings(**updates):
    return Settings(
        _env_file=None,
        app_env="test",
        groq_api_key="fictional-provider-test-credential",
        groq_requests_per_minute=600,
        groq_burst_capacity=20,
        **updates,
    )


def _success():
    return {
        "choices": [{"finish_reason": "stop", "message": {"content": "{}"}}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 5, "total_tokens": 12},
    }


def _tool(settings, provider, *, sleeps=None):
    async def sleep(delay):
        if sleeps is not None:
            sleeps.append(delay)

    return _GroqTool(
        settings,
        transport=httpx.MockTransport(provider),
        rate_limiter=AsyncTokenBucket(600, 20),
        sleep=sleep,
        jitter=lambda _low, _high: 0.25,
    )


@pytest.mark.asyncio
async def test_rate_limit_retry_honors_retry_after_and_records_usage():
    requests = []
    sleeps = []

    def provider(request):
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"Retry-After": "1"})
        return httpx.Response(200, json=_success())

    tool = _tool(_settings(groq_max_attempts=2), provider, sleeps=sleeps)
    with collect_groq_call_telemetry() as telemetry:
        result = await tool._post(
            "chat/completions",
            3,
            "INCIDENT_ANALYSIS",
            retry_rate_limits=True,
            json={"model": "primary-model"},
        )

    assert len(requests) == 2
    assert sleeps == [1.0]
    assert result["usage"]["total_tokens"] == 12
    summary = telemetry.summary()
    assert summary["call_count"] == 2
    assert summary["total_tokens"] == 12
    assert [call["error_code"] for call in summary["calls"]] == [
        "RATE_LIMITED",
        None,
    ]


@pytest.mark.asyncio
async def test_fallback_model_is_used_only_after_primary_rate_limit_retries():
    models = []

    def provider(request):
        import json

        models.append(json.loads(request.content)["model"])
        if len(models) <= 2:
            return httpx.Response(429)
        return httpx.Response(200, json=_success())

    tool = _tool(_settings(groq_max_attempts=2), provider)
    with collect_groq_call_telemetry() as telemetry:
        result = await tool._post(
            "chat/completions",
            3,
            "INCIDENT_ANALYSIS",
            retry_rate_limits=True,
            fallback_model="fallback-model",
            json={"model": "primary-model"},
        )
    assert result["usage"]["total_tokens"] == 12
    assert models == ["primary-model", "primary-model", "fallback-model"]
    assert [call["model_id"] for call in telemetry.summary()["calls"]] == models


@pytest.mark.asyncio
async def test_non_rate_limit_provider_error_does_not_use_fallback():
    models = []

    def provider(request):
        import json

        models.append(json.loads(request.content)["model"])
        return httpx.Response(500)

    tool = _tool(_settings(groq_max_attempts=2), provider)
    with pytest.raises(ProviderAdapterError) as error:
        await tool._post(
            "chat/completions",
            3,
            "INCIDENT_ANALYSIS",
            retry_rate_limits=True,
            fallback_model="fallback-model",
            json={"model": "primary-model"},
        )
    assert error.value.code == "INCIDENT_ANALYSIS_FAILED"
    assert models == ["primary-model", "primary-model"]


@pytest.mark.asyncio
async def test_rate_limiter_waits_for_a_token_and_is_shared_by_groq_stages():
    now = [0.0]
    sleeps = []

    async def advance_clock(delay):
        sleeps.append(delay)
        now[0] += delay

    limiter = AsyncTokenBucket(
        60,
        1,
        clock=lambda: now[0],
        sleep=advance_clock,
    )
    await limiter.acquire()
    await limiter.acquire()
    assert sleeps == [1.0]

    settings = _settings()
    adapters = [
        GroqIncidentAnalysisClassifier(settings),
        GroqSeverityAssessor(settings),
        GroqIncidentAnalysisReviewer(settings),
        GroqIncidentAnalysisReviser(settings),
    ]
    assert all(adapter._rate_limiter is adapters[0]._rate_limiter for adapter in adapters)


@pytest.mark.asyncio
async def test_rate_limiter_deadline_does_not_count_a_non_request_as_provider_call():
    class ExpiredLimiter:
        async def acquire(self, *, deadline=None):
            raise TimeoutError

    tool = _GroqTool(
        _settings(),
        transport=httpx.MockTransport(
            lambda _request: pytest.fail("provider request should not be sent")
        ),
        rate_limiter=ExpiredLimiter(),
    )
    with collect_groq_call_telemetry() as telemetry:
        with pytest.raises(ProviderAdapterError) as error:
            await tool._post(
                "chat/completions",
                3,
                "INCIDENT_ANALYSIS",
                retry_rate_limits=True,
                json={"model": "primary-model"},
            )
    assert error.value.code == "PROCESSING_TIMEOUT"
    assert telemetry.summary()["call_count"] == 0


@pytest.mark.asyncio
async def test_total_deadline_cancels_a_slow_provider_request():
    calls = []

    async def provider(_request):
        calls.append(True)
        await asyncio.sleep(0.2)
        return httpx.Response(200, json=_success())

    tool = _tool(_settings(
        groq_max_attempts=3,
        groq_total_deadline_seconds=0.02,
    ), provider)
    with collect_groq_call_telemetry() as telemetry:
        with pytest.raises(ProviderAdapterError) as error:
            await tool._post(
                "chat/completions",
                1,
                "INCIDENT_ANALYSIS",
                retry_rate_limits=True,
                json={"model": "primary-model"},
            )
    assert error.value.code == "PROCESSING_TIMEOUT"
    assert calls == [True]
    assert telemetry.summary()["call_count"] == 1

