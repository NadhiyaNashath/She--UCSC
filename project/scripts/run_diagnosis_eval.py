"""Subset, full and ablation runs for docs/multi-agent-diagnosis.md.

Reuses run_eval.py's case runner, retries and metrics unchanged, and writes to
docs/evidence/diagnosis/<label>/ so the committed evidence is never overwritten.
Every output records the run configuration (model, temperatures, prompt hashes,
git commit and working-tree diff hash, flags) and its hash.

Ablations:
  full_pipeline        the production job, as run_eval.py runs it
  no_critic            the production job with the Severity Critic replaced by a
                       pass-through that always agrees (no model call, no revision)
  classifier_only      the classifier alone ("single agent")
  classifier_assessor  classifier then assessor, no critic
  single_agent_rubric  the proposal's single-agent baseline: one call whose prompt carries the
                       assessor's factor checklist and rubric
                       (app/agents/incident_analysis/second_opinion.py)
  verified_pipeline    classifier + assessor + that single-agent call as an independent
                       verifier, no critic: disagreement keeps the higher severity and sends
                       the report to a person (reason reviewer_disagreement); assessor
                       failures fall back to the verifier's severity (policy second_opinion)
  handoff_pipeline     verified_pipeline run as the report graph's Incident Analysis node, with
                       Integrity's one-round handoff (build_report_graph): when Integrity finds
                       the analysis omitted missing information or required fields, the
                       analysis re-runs once with that reason. No report history, so only the
                       missing-description check can fire

Options:
  --cases FILE                 another case file (e.g. the held-out split)
  --ids a,b                    a subset of case IDs
  --assessor-policy P          human_review | classifier_severity | second_opinion
                               (default: second_opinion for verified_pipeline, else human_review)
  --schema-retry               enable the assessor's schema-reminder retry
  --no-brace-repair            validate assessor/reviser JSON strictly (pre-Fix-1 parsing)
  --strip-tap-details          ignore the cases' tap_details, for the paired comparison
                               with tests/eval/tap_details_cases.jsonl
  --resume                     keep finished cases of the same label, only when the
                               configuration hash matches (for runs split across days)

Token cost: about 3.6K tokens per case for full_pipeline, 3.0K for no_critic,
0.7K for classifier_only (measured on the 2026-11-29 and 2026-12-01 runs), about 1.2K for
single_agent_rubric (measured on 2026-12-05), about 4K for verified_pipeline (estimated:
classifier, assessor and verifier).
"""

import argparse
import asyncio
import functools
import hashlib
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

ABLATIONS = ("full_pipeline", "no_critic", "classifier_only", "classifier_assessor", "single_agent_rubric",
             "verified_pipeline", "handoff_pipeline")


class AlwaysAgreeReviewer:
    """Critic removed: endorse the first assessment without a model call."""

    async def review(self, **kwargs):
        from app.modules.reports.analysis_review import IncidentAnalysisReview

        return IncidentAnalysisReview.model_validate({
            "reason_code": "agree",
            "factor_values": {"physical_contact": "unknown"},
        })


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_config(args, settings, cases_path: Path) -> dict:
    from app.agents.incident_analysis import second_opinion, severity_assessor
    from app.modules.reports import analysis_review, provider_tools

    def git(*command):
        try:
            return subprocess.run(["git", *command], cwd=PROJECT_ROOT, capture_output=True, text=True,
                                  check=True).stdout
        except Exception:
            return ""

    config = {
        "ablation": args.ablation,
        "model": settings.groq_translation_model,
        "fallback_model": settings.groq_fallback_model,
        "temperature": 0,
        "seed": None,  # Groq documents seed as best effort; it did not make outputs deterministic.
        "reasoning_effort": "low",
        "case_file": str(cases_path.relative_to(PROJECT_ROOT)),
        "case_file_sha": _sha(cases_path.read_text(encoding="utf-8")),
        "case_retries": args.case_retries,
        "assessor_failure_policy": args.assessor_policy,
        "schema_retry": args.schema_retry,
        "schema_retry_temperature": settings.report_severity_schema_retry_temperature,
        "brace_repair": not args.no_brace_repair,
        "strip_tap_details": args.strip_tap_details,
        "prompts_sha": {
            "classifier": _sha(provider_tools.INCIDENT_ANALYSIS_SYSTEM_PROMPT),
            "assessor": _sha(severity_assessor.SEVERITY_ASSESSOR_SYSTEM_PROMPT),
            "critic": _sha(analysis_review.INCIDENT_ANALYSIS_REVIEW_SYSTEM_PROMPT),
            "reviser": _sha(analysis_review.INCIDENT_ANALYSIS_REVISION_SYSTEM_PROMPT),
            "second_opinion": _sha(second_opinion.build_prompt()),
        },
        "git_head": git("rev-parse", "HEAD").strip(),
        "git_diff_sha": _sha(git("diff", "HEAD", "--", "app")),
        "provider": {
            "max_attempts": settings.groq_max_attempts,
            "total_deadline_seconds": settings.groq_total_deadline_seconds,
            "requests_per_minute": settings.groq_requests_per_minute,
        },
    }
    config["config_sha"] = _sha(json.dumps(config, sort_keys=True))
    return config


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ablation", choices=ABLATIONS, required=True)
    parser.add_argument("--label", required=True, help="Output folder name under docs/evidence/diagnosis/")
    parser.add_argument("--cases", type=Path, default=None)
    parser.add_argument("--ids", default="", help="Comma-separated case IDs; all cases when omitted.")
    parser.add_argument("--case-retries", type=int, default=1)
    parser.add_argument("--assessor-policy", choices=("human_review", "classifier_severity", "second_opinion"),
                        default=None)
    parser.add_argument("--schema-retry", action="store_true")
    parser.add_argument("--no-brace-repair", action="store_true")
    parser.add_argument("--strip-tap-details", action="store_true",
                        help="ignore the cases' tap_details (the without-context half of a paired run)")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.assessor_policy is None:
        args.assessor_policy = ("second_opinion" if args.ablation in ("verified_pipeline", "handoff_pipeline")
                                else "human_review")
    if args.assessor_policy == "second_opinion" and args.ablation not in ("verified_pipeline", "handoff_pipeline"):
        parser.error("--assessor-policy second_opinion needs --ablation verified_pipeline or handoff_pipeline")

    if args.schema_retry:
        os.environ["REPORT_SEVERITY_SCHEMA_RETRY"] = "true"
    import run_eval
    from app.agents.incident_analysis import severity_assessor
    from app.agents.incident_analysis.job import IncidentAnalysisJob
    from app.core.config import get_settings
    from app.modules.reports import analysis_review

    if args.cases is not None:
        run_eval.CASE_FILE = args.cases.resolve()
    cases_path = Path(run_eval.CASE_FILE)
    cases = run_eval._load_cases() if args.cases is None else [
        json.loads(line) for line in cases_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.ids:
        wanted = set(args.ids.split(","))
        unknown = wanted - {case["id"] for case in cases}
        if unknown:
            parser.error(f"unknown case IDs: {sorted(unknown)}")
        cases = [case for case in cases if case["id"] in wanted]

    variant = args.ablation
    if args.ablation == "single_agent_rubric":
        # Same classifier call, prompt carrying the rubric; factors checked then dropped.
        from app.agents.incident_analysis.second_opinion import GroqSecondOpinionClassifier
        run_eval.GroqIncidentAnalysisClassifier = GroqSecondOpinionClassifier
        variant = "classifier_only"
    if args.ablation in ("verified_pipeline", "handoff_pipeline"):
        run_eval.VERIFIER = True
        run_eval.CRITIC_ENABLED = False
        run_eval.HANDOFF = args.ablation == "handoff_pipeline"
        variant = "full_pipeline"
    if args.ablation == "no_critic":
        run_eval.GroqIncidentAnalysisReviewer = lambda settings: AlwaysAgreeReviewer()
        variant = "full_pipeline"
    run_eval.IncidentAnalysisJob = functools.partial(
        IncidentAnalysisJob, assessor_failure_policy=args.assessor_policy)
    run_eval.STRIP_TAP_DETAILS = args.strip_tap_details
    if args.no_brace_repair:
        def strict(content):
            return severity_assessor.SeverityAssessment.model_validate_json(content)
        severity_assessor.parse_severity_assessment = strict
        analysis_review.parse_severity_assessment = strict

    settings = get_settings()
    if not settings.groq_api_key:
        parser.error("GROQ_API_KEY is missing")
    config = run_config(args, settings, cases_path)

    out = run_eval.EVIDENCE_DIR / "diagnosis" / args.label
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{args.ablation}.json"
    kept = {}
    if args.resume and path.exists():
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved.get("run_config", {}).get("config_sha") != config["config_sha"]:
            parser.error("--resume refused: the saved run used a different configuration "
                         f"({saved.get('run_config', {}).get('config_sha')} != {config['config_sha']})")
        kept = {r["id"]: r for r in saved["results"] if r["completed"]}
        config["resumed_from"] = saved.get("run_config", {}).get("started_at")

    async def run():
        results = []
        refused = 0
        for case in cases:
            if case["id"] in kept:
                results.append(kept[case["id"]])
                continue
            if refused >= run_eval.RATE_LIMIT_STOP:
                results.append(run_eval._not_run(case))
                continue
            result = await run_eval._run_case(case, variant, settings, args.case_retries)
            results.append(result)
            refused = refused + 1 if "RATE_LIMITED" in result["failure_reason_codes"] else 0
            print(f"{args.ablation} {len(results)}/{len(cases)} {case['id']} "
                  f"{'done' if result['completed'] else result['failure_reason_codes']}", file=sys.stderr, flush=True)
        return run_eval._variant_payload(variant, cases, results, settings, args.case_retries)

    config["started_at"] = config.get("resumed_from") or datetime.now(timezone.utc).isoformat()
    payload = asyncio.run(run())
    payload["variant"] = args.ablation
    payload["case_ids"] = [case["id"] for case in cases]
    payload["run_config"] = config
    payload["not_run"] = [r["id"] for r in payload["results"] if r["failure_reason_codes"] == ["NOT_RUN"]]

    path.write_text(json.dumps(payload, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    (out / f"{args.ablation}.md").write_text(run_eval._comparison_markdown([payload]), encoding="utf-8")
    print(json.dumps({
        "ablation": args.ablation, "label": args.label, "cases": len(cases),
        "completed": payload["completed_jobs"], "failed": payload["failed_cases"], "not_run": payload["not_run"],
        "accuracy": {k: v["accuracy"] for k, v in payload["metrics"]["field_accuracy"].items()},
        "verifier": payload["metrics"]["verifier"],
        "handoff": payload["metrics"].get("handoff"),
        "calls": payload["call_metrics"]["call_count"], "tokens": payload["call_metrics"]["total_tokens"],
        "config_sha": config["config_sha"],
    }, indent=2))


if __name__ == "__main__":
    main()
