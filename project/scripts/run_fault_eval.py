"""Fault injection: what happens to reports when model calls fail. No model calls, no tokens.

Runs the real IncidentAnalysisJob with stand-in agents that always give the expected answer,
and makes each model call fail with probability p. Because every answer is right when it
arrives, the only difference between designs is how they cope with a failed call.

Designs:
  single_agent        one call (the rubric-carrying single-agent prompt); its own severity is kept
  multi_agent         live design (since 2026-12-06): classifier and verifier run together and
                      either stands in if the other fails; then the severity assessor, with the
                      verifier's severity as its fallback (policy second_opinion)
  multi_agent_before  the design before 2026-12-06, kept for comparison: verifier after the
                      classifier, no stand-in, and an assessor failure sends the report to a
                      person (policy human_review)

For each design and failure rate it reports, over all cases x repetitions:
  analysed        the analysis completed
  serious_high    reports that should escalate and reached an officer at HIGH priority
  serious_std     reports that should escalate but reached an officer only at standard priority
  reached_nobody  reports that should escalate and reached no officer (expected 0)
  calls           model calls attempted per report

    python scripts/run_fault_eval.py --cases tests/eval/heldout_cases.jsonl --reps 200
"""

import argparse
import asyncio
import json
import random
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.incident_analysis.job import IncidentAnalysisJob  # noqa: E402
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput  # noqa: E402
from app.agents.incident_analysis.severity_assessor import (  # noqa: E402
    SEVERITY_FACTOR_NAMES, SeverityAssessment,
)
from app.modules.reports.analysis_review import (  # noqa: E402
    MockIncidentAnalysisReviewer, MockIncidentAnalysisReviser,
)

DESIGNS = ("single_agent", "multi_agent", "multi_agent_before")
REPORT_ID = UUID("00000000-0000-4000-8000-0000000000f1")
TOKEN = UUID("00000000-0000-4000-8000-0000000000f2")


class InjectedFailure(RuntimeError):
    """A model call that failed (timeout, rate limit or malformed reply)."""


class Calls:
    def __init__(self, rng: random.Random, rate: float):
        self.rng, self.rate, self.count = rng, rate, 0

    def attempt(self) -> None:
        self.count += 1
        if self.rng.random() < self.rate:
            raise InjectedFailure("injected")


def oracle_analysis(case: dict) -> IncidentAnalysisOutput:
    expected = case["expected"]
    serious = expected["escalated"] and expected["severity"] != "high"
    return IncidentAnalysisOutput.model_validate({
        "incident_type": expected["incident_type"], "severity": expected["severity"], "confidence": 0.95,
        # A report that should escalate below high severity escalates on a serious red flag.
        "red_flags": ["injury"] if serious else [],
        "missing_details": [], "summary_en": "A fictional report.",
    })


class OracleClassifier:
    def __init__(self, case: dict, calls: Calls, *, verifier_for=None):
        self.case, self.calls, self.verifier_for = case, calls, verifier_for

    async def classify(self, **_):
        if self.verifier_for is not None and self.verifier_for.failed:
            # Before 2026-12-06 the verifier ran only after the classifier succeeded.
            raise InjectedFailure("not reached")
        self.calls.attempt()
        return oracle_analysis(self.case)


class SequentialClassifier(OracleClassifier):
    """The classifier of the earlier design: remembers whether it failed."""

    failed = False

    async def classify(self, **kwargs):
        try:
            return await super().classify(**kwargs)
        except InjectedFailure:
            self.failed = True
            raise


class OracleAssessor:
    def __init__(self, case: dict, calls: Calls | None):
        self.case, self.calls = case, calls

    async def assess(self, **_):
        if self.calls is None:  # single agent: no assessor stage exists
            raise InjectedFailure("absent")
        self.calls.attempt()
        severity = self.case["expected"]["severity"]
        return SeverityAssessment.model_validate({
            "factors": {name: {"value": "unknown", "evidence_note": "not stated"} for name in SEVERITY_FACTOR_NAMES},
            "severity": severity, "confidence": 0.95, "rationale": f"The evidence supports {severity} severity.",
        })


class Repository:
    def __init__(self, case: dict):
        self.outcome = None
        self.report = SimpleNamespace(english_text=case["text"], redacted_source_text=case["text"],
                                      subject="me", time_period="unknown")

    def start_report_analysis(self, *_):
        return SimpleNamespace(state="pending", generation_token=TOKEN)

    def get_report_analysis_input(self, *_):
        return self.report

    def complete_report_analysis(self, *_, **decision):
        self.outcome = ("completed", decision.get("escalate"), decision.get("priority"))

    def fail_report_analysis(self, *args):
        self.outcome = ("failed", True, args[-1])


class QuietLogger:
    def info(self, *_):
        pass

    warning = info


async def run_once(case: dict, design: str, rate: float, seed: int) -> tuple[tuple, int]:
    calls = Calls(random.Random(seed), rate)
    repository = Repository(case)
    multi = design != "single_agent"
    classifier = SequentialClassifier(case, calls) if design == "multi_agent_before" else OracleClassifier(case, calls)
    verifier = None
    if multi:
        verifier = OracleClassifier(case, calls, verifier_for=classifier if design == "multi_agent_before" else None)
    job = IncidentAnalysisJob(
        repository, classifier, MockIncidentAnalysisReviewer([]), MockIncidentAnalysisReviser(),
        severity_assessor=OracleAssessor(case, calls if multi else None), model_id="fault-eval",
        logger=QuietLogger(), critic_enabled=False,
        verifier=verifier,
        assessor_failure_policy={"single_agent": "classifier_severity", "multi_agent": "second_opinion",
                                 "multi_agent_before": "human_review"}[design],
    )
    await job(REPORT_ID, "lk", "western")
    return repository.outcome, calls.count


async def evaluate(cases: list[dict], rates: list[float], reps: int) -> list[dict]:
    rows = []
    for rate in rates:
        for design in DESIGNS:
            total = analysed = serious = serious_high = serious_std = nobody = calls = 0
            for rep in range(reps):
                for index, case in enumerate(cases):
                    # Same seed per case and repetition for every design: a paired comparison.
                    outcome, used = await run_once(case, design, rate, seed=rep * 100_003 + index)
                    total += 1
                    calls += used
                    state, escalated, priority = outcome
                    analysed += state == "completed"
                    if case["expected"]["escalated"]:
                        serious += 1
                        if not escalated:
                            nobody += 1
                        elif priority == "high":
                            serious_high += 1
                        else:
                            serious_std += 1
            rows.append({"failure_rate": rate, "design": design, "reports": total,
                         "analysed": analysed / total, "serious": serious,
                         "serious_high": serious_high / serious if serious else None,
                         "serious_std": serious_std / serious if serious else None,
                         "reached_nobody": nobody, "calls_per_report": calls / total})
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--cases", type=Path, default=PROJECT_ROOT / "tests" / "eval" / "heldout_cases.jsonl")
    parser.add_argument("--rates", default="0,0.05,0.1,0.3")
    parser.add_argument("--reps", type=int, default=200)
    parser.add_argument("--out", type=Path, default=PROJECT_ROOT / "docs" / "evidence" / "diagnosis" / "fault_eval.json")
    args = parser.parse_args()
    cases = [json.loads(line) for line in args.cases.read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = asyncio.run(evaluate(cases, [float(r) for r in args.rates.split(",")], args.reps))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"cases": str(args.cases.relative_to(PROJECT_ROOT).as_posix()),
                                    "reps": args.reps, "rows": rows}, indent=2), encoding="utf-8")
    print("| Failure rate per call | Design | Analysed | Serious at high priority | Serious at standard only "
          "| Reached nobody | Calls per report |")
    print("|---|---|---|---|---|---|---|")
    for row in rows:
        print(f"| {row['failure_rate']:.0%} | {row['design']} | {row['analysed']:.1%} | {row['serious_high']:.1%} | "
              f"{row['serious_std']:.1%} | {row['reached_nobody']} | {row['calls_per_report']:.2f} |")
    print(f"\nSaved {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
