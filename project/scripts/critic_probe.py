"""Probe the Severity Critic and Reviser on their own, through the real job code.

Two questions decide whether the critic is worth keeping:

1. clean:  given the assessor's real output, does the critic leave correct
           severities alone, and does it fix wrong ones?
2. seeded: given a deliberately under-rated assessment (severity one step down,
           and the factors that justified it reset to unknown, so the factors
           stay consistent), does the critic catch it from the report text alone?

The assessor runs once per case and is cached, so every critic version is
judged on identical inputs. The classifier is replaced by a fixed stub, because
the critic stages never use its severity and receive no red flags.

Usage:
  python scripts/critic_probe.py --critic v2 --label heldout_v2 \
      --cases tests/eval/heldout_cases.jsonl
  python scripts/critic_probe.py --critic v1 --label heldout_v1 \
      --cases tests/eval/heldout_cases.jsonl     # reuses the cached assessments
  python scripts/critic_probe.py --critic v2 --label dev_problem \
      --ids borderline_touch_01,medium_stalking_03,unknown_01 --repeats 3 --no-seeded
"""

import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import sys
import types
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

import run_eval  # noqa: E402
from app.agents.incident_analysis import job as job_module  # noqa: E402
from app.agents.incident_analysis.job import IncidentAnalysisJob  # noqa: E402
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput  # noqa: E402
from app.agents.incident_analysis.severity_assessor import (  # noqa: E402
    SEVERITY_FACTOR_NAMES,
    GroqSeverityAssessor,
    SeverityAssessment,
)
from app.core.config import get_settings  # noqa: E402
from app.modules.reports import analysis_review  # noqa: E402

OUT_DIR = run_eval.EVIDENCE_DIR / "diagnosis" / "critic_probe"
CACHE = OUT_DIR / "assessor_cache.json"
RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3}
HIGH_FACTORS = ("weapon_involved", "threat_made", "injury", "immediate_danger")
MEDIUM_FACTORS = ("repetition_or_persistence", "physical_contact", "victim_feels_unsafe")


def _use_v1():
    """Restore the v1 critic (with the reviser-v2 it shipped with), ungated.

    The prompts are read from git: HEAD first, then older commits. v1 had no
    gates and ignored the confirmation verdict, so the gates become
    pass-throughs and the confirming critic call is answered with agree (its
    verdict never changed a v1 result).
    """
    path = "app/modules/reports/analysis_review.py"
    commits = ["HEAD", *subprocess.run(
        ["git", "log", "--format=%H", "-S", "severity-critic-v1", "--", path],
        cwd=PROJECT_ROOT, capture_output=True, text=True, check=True,
    ).stdout.split()]
    text = None
    for commit in commits:
        candidate = subprocess.run(
            ["git", "show", f"{commit}:./{path}"],
            cwd=PROJECT_ROOT, capture_output=True, text=True,
        ).stdout
        if '"Prompt version: severity-critic-v1.' in candidate:
            text = candidate
            break
    if text is None:
        raise SystemExit("could not find the v1 critic prompt in git history")
    old = types.ModuleType("_analysis_review_v1")
    exec(compile(text, "analysis_review_v1", "exec"), old.__dict__)
    analysis_review.INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT = old.INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT
    analysis_review.INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT = old.INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT
    job_module.challenge_grounds = (
        lambda assessment, critique: None if critique.reason_code == "agree" else "disputed_factor"
    )
    job_module.revision_acceptable = lambda initial, critique, revised: True
    return True


class FixedAssessor:
    def __init__(self, assessment):
        self.assessment = assessment

    async def assess(self, **_kwargs):
        return self.assessment


class StubClassifier:
    def __init__(self, case):
        self.case = case

    async def classify(self, **_kwargs):
        return IncidentAnalysisOutput.model_validate({
            "incident_type": self.case["expected"]["incident_type"],
            "severity": "unknown",
            "confidence": 0.9,
            "red_flags": [],
            "missing_details": [],
            "summary_en": "Synthetic probe summary.",
        })


class CountingReviewer:
    """Records verdicts; in v1 mode answers the confirming call with agree."""

    def __init__(self, inner, *, v1):
        self.inner = inner
        self.v1 = v1
        self.verdicts = []

    async def review(self, **kwargs):
        if self.v1 and self.verdicts:
            result = analysis_review.IncidentAnalysisReview.model_validate(
                {"reason_code": "agree", "factor_values": {"physical_contact": "unknown"}})
        else:
            result = await self.inner.review(**kwargs)
        self.verdicts.append(result.model_dump(mode="json"))
        return result


class RevisionRecorder(run_eval.RecordingReviser):
    """Also keeps what the reviser returned, so gate decisions can be checked."""

    def __init__(self, inner):
        super().__init__(inner)
        self.revisions = []

    async def revise(self, **kwargs):
        result = await super().revise(**kwargs)
        self.revisions.append({"severity": result.severity, "factor_values": result.factors.values_only()})
        return result


class GateLogger:
    def __init__(self):
        self.codes = []

    def info(self, message, *args, **_kwargs):
        if message.startswith("incident_analysis_severity_stage") and "reason_code=%s" in message:
            stage, code = args[1], args[2]
            if code in {"challenge_ungrounded", "revision_rejected", "revision_unconfirmed"}:
                self.codes.append(f"{stage}:{code}")

    def warning(self, *_args, **_kwargs):
        return None


def load_assessment(data: dict) -> SeverityAssessment:
    """JSON dumps carry confidence as a string; the strict schema wants a number."""
    return SeverityAssessment.model_validate({**data, "confidence": float(data["confidence"])})


def seed_under_rating(assessment: SeverityAssessment) -> SeverityAssessment | None:
    """One step lower, with the factors that justified the original reset."""
    if assessment.severity == "high":
        target, reset = "medium", HIGH_FACTORS
    elif assessment.severity == "medium":
        target, reset = "low", (*HIGH_FACTORS, *MEDIUM_FACTORS)
    else:
        return None
    data = assessment.model_dump(mode="json")
    for name in reset:
        if data["factors"][name]["value"] == "yes":
            data["factors"][name] = {"value": "unknown", "evidence_note": "not stated"}
    data["severity"] = target
    data["rationale"] = f"The available evidence supports {target} severity."
    return load_assessment(data)


async def run_review(case, assessment, settings, *, v1):
    repository = run_eval.MemoryAnalysisRepository(case)
    reviewer = CountingReviewer(analysis_review.GroqIncidentAnalysisReviewer(settings), v1=v1)
    reviser = RevisionRecorder(analysis_review.GroqIncidentAnalysisReviser(settings))
    logger = GateLogger()
    job = IncidentAnalysisJob(
        repository, StubClassifier(case), reviewer, reviser,
        severity_assessor=FixedAssessor(assessment),
        model_id=settings.groq_translation_model,
        tool_runner=None,
        severity_self_consistency_threshold=0.0,  # one assessment, no samples
        provider_call_timeout_seconds=settings.groq_total_deadline_seconds,
        logger=logger,
    )
    await job(uuid4(), "lk", "western")
    final = repository.completed["analysis"]["severity"] if repository.completed else None
    return {
        "input_severity": assessment.severity,
        "final_severity": final,
        "critic_verdicts": [v["reason_code"] for v in reviewer.verdicts],
        "critic_factor_values": [v["factor_values"] for v in reviewer.verdicts],
        "reviser_called": bool(reviser.reason_codes),
        "reviser_failed": reviser.failure,
        "revisions": reviser.revisions,
        "gates": logger.codes,
    }


async def assess_cached(cases, settings):
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    assessor = GroqSeverityAssessor(settings)
    for case in cases:
        if case["id"] in cache:
            continue
        text = case.get("english_text", case["text"])
        try:
            result = await assessor.assess(
                report_text=text,
                incident_type=case["expected"]["incident_type"],
                red_flags=[],
            )
            cache[case["id"]] = result.model_dump(mode="json")
        except Exception as error:  # recorded, never retried silently
            cache[case["id"]] = {"error": run_eval._error_code(error)}
        CACHE.write_text(json.dumps(cache, indent=2) + "\n", encoding="utf-8")
        print(f"assessed {case['id']}: {cache[case['id']].get('severity', 'error')}",
              file=sys.stderr, flush=True)
    return cache


def summarize(rows):
    # A critic call that failed (rate limit, invalid reply) leaves the
    # assessor's severity in place. That is not the critic agreeing, so those
    # rows are counted apart and never scored.
    unavailable = [r for r in rows if not r["critic_verdicts"] or r["reviser_failed"]]
    rows = [r for r in rows if r not in unavailable]
    clean = [r for r in rows if r["mode"] == "clean"]
    seeded = [r for r in rows if r["mode"] == "seeded"]

    def challenged(r):
        return bool(r["critic_verdicts"]) and r["critic_verdicts"][0] != "agree"

    clean_right = [r for r in clean if r["input_severity"] == r["expected"]]
    clean_wrong = [r for r in clean if r["input_severity"] != r["expected"]]
    return {
        "critic_or_reviser_unavailable (not scored)": len(unavailable),
        "clean": {
            "cases": len(clean),
            "assessor_correct": len(clean_right),
            "challenges_on_correct": sum(challenged(r) for r in clean_right),
            "harmed (correct -> wrong)": sum(r["final_severity"] != r["expected"] for r in clean_right),
            "assessor_wrong": len(clean_wrong),
            "challenges_on_wrong": sum(challenged(r) for r in clean_wrong),
            "fixed (wrong -> correct)": sum(r["final_severity"] == r["expected"] for r in clean_wrong),
            "under_rated_after": sum(
                r["expected"] != "unknown" and r["final_severity"] is not None
                and RANK[r["final_severity"]] < RANK[r["expected"]] for r in clean),
            "no_result": sum(r["final_severity"] is None for r in clean),
        },
        "seeded": {
            "cases": len(seeded),
            "challenged": sum(challenged(r) for r in seeded),
            "caught (restored to expected)": sum(r["final_severity"] == r["expected"] for r in seeded),
            "raised but not to expected": sum(
                r["final_severity"] not in (None, r["expected"], r["input_severity"]) for r in seeded),
            "left under-rated": sum(r["final_severity"] == r["input_severity"] for r in seeded),
            "no_result": sum(r["final_severity"] is None for r in seeded),
        },
        "gates": {
            code: sum(code in r["gates"] for r in rows)
            for code in ("critic:challenge_ungrounded", "reviser:revision_rejected",
                         "critic_after_revision:revision_unconfirmed")
        },
    }


async def main_async(args):
    settings = get_settings()
    if not settings.groq_api_key:
        raise SystemExit("GROQ_API_KEY is missing")
    v1 = args.critic == "v1" and _use_v1()
    cases = [json.loads(line) for line in args.cases.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.ids:
        wanted = set(args.ids.split(","))
        cases = [case for case in cases if case["id"] in wanted]
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cache = await assess_cached(cases, settings)

    rows = []
    for case in cases:
        cached = cache[case["id"]]
        if "error" in cached:
            rows.append({"id": case["id"], "mode": "assessor_failed", "error": cached["error"]})
            continue
        initial = load_assessment(cached)
        expected = case["expected"]["severity"]
        plans = [("clean", initial)] * args.repeats
        if not args.no_seeded and initial.severity == expected:
            seeded = seed_under_rating(initial)
            if seeded is not None:
                plans.append(("seeded", seeded))
        for mode, assessment in plans:
            result = await run_review(case, assessment, settings, v1=v1)
            rows.append({"id": case["id"], "mode": mode, "expected": expected, **result})
            print(f"{args.critic} {mode} {case['id']}: {result['input_severity']} -> "
                  f"{result['final_severity']} {result['critic_verdicts']} {result['gates']}",
                  file=sys.stderr, flush=True)

    scored = [r for r in rows if r["mode"] in ("clean", "seeded")]
    unavailable = sum(not r["critic_verdicts"] or bool(r["reviser_failed"]) for r in scored)
    if scored and unavailable / len(scored) > 0.1:
        print(f"INVALID RUN: critic or reviser unavailable on {unavailable}/{len(scored)} reviews "
              "(usually the provider's rate limit); results not written.", file=sys.stderr)
        raise SystemExit(2)
    payload = {
        "critic": args.critic,
        "cases_file": str(args.cases.relative_to(PROJECT_ROOT)) if args.cases.is_absolute() else str(args.cases),
        "model": settings.groq_translation_model,
        "summary": summarize([r for r in rows if r["mode"] in ("clean", "seeded")]),
        "rows": rows,
    }
    path = OUT_DIR / f"{args.label}.json"
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2))
    print(f"wrote {path}", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--critic", choices=("v1", "v2"), required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--cases", type=Path, default=run_eval.CASE_FILE)
    parser.add_argument("--ids")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--no-seeded", action="store_true")
    args = parser.parse_args()
    args.cases = args.cases if args.cases.is_absolute() else (Path.cwd() / args.cases).resolve()
    asyncio.run(main_async(args))


if __name__ == "__main__":
    main()
