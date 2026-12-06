"""Fault-injection eval: real job, stand-in agents, injected call failures."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import run_fault_eval  # noqa: E402

CASES = [
    {"id": "a", "text": "A man followed me home twice.",
     "expected": {"incident_type": "stalking", "severity": "medium", "escalated": False}},
    {"id": "b", "text": "He showed a knife and said he would hurt me.",
     "expected": {"incident_type": "threat", "severity": "high", "escalated": True}},
    {"id": "c", "text": "Someone pushed me and I was bleeding.",
     "expected": {"incident_type": "assault", "severity": "medium", "escalated": True}},
]


@pytest.mark.asyncio
async def test_without_failures_every_design_analyses_everything_correctly():
    rows = await run_fault_eval.evaluate(CASES, [0.0], reps=1)
    for row in rows:
        assert row["analysed"] == 1 and row["serious_high"] == 1 and row["reached_nobody"] == 0
    assert {row["design"]: row["calls_per_report"] for row in rows} == {
        "single_agent": 1, "multi_agent": 3, "multi_agent_before": 3}


@pytest.mark.asyncio
async def test_when_every_call_fails_no_serious_report_is_lost():
    rows = await run_fault_eval.evaluate(CASES, [1.0], reps=1)
    for row in rows:
        # Nothing completes, but every serious report still reaches an officer.
        assert row["analysed"] == 0 and row["reached_nobody"] == 0 and row["serious_std"] == 1
