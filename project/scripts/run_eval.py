"""Run synthetic incident-analysis variants through live Groq adapters."""

import argparse
import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path
import random
import sys
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from app.agents.incident_analysis.job import (  # noqa: E402
    IncidentAnalysisJob,
    apply_garbage_confidence_safeguard,
)
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput  # noqa: E402
from app.agents.incident_analysis.memory_repository import (  # noqa: E402
    MemoryAnalysisRepository as _MemoryAnalysisRepository,
)
from app.agents.incident_analysis.second_opinion import GroqSecondOpinionClassifier  # noqa: E402
from app.agents.incident_analysis.severity_assessor import (  # noqa: E402
    GroqSeverityAssessor,
)
from app.agents.incident_analysis.node import AnalysisInput, IncidentAnalysisNode  # noqa: E402
from app.agents.integrity.agent import IntegrityAgent  # noqa: E402
from app.agents.orchestrator.graphs import build_report_graph  # noqa: E402
from app.agents.orchestrator.rules import escalation_decision  # noqa: E402
from app.shared.schemas.case_record import CaseRecord, ReportRecord  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.modules.reports.analysis_review import (  # noqa: E402
    GroqIncidentAnalysisReviewer,
    GroqIncidentAnalysisReviser,
)
from app.modules.reports.provider_tools import (  # noqa: E402
    GroqIncidentAnalysisClassifier,
    collect_groq_call_telemetry,
)

CASE_FILE = PROJECT_ROOT / "tests" / "eval" / "cases.jsonl"
EVIDENCE_DIR = PROJECT_ROOT / "docs" / "evidence"
VARIANTS = (
    "classifier_only",
    "classifier_assessor",
    "full_pipeline",
)
SEVERITY_ORDER = ("low", "medium", "high", "unknown")
SEVERITY_RANK = {"unknown": 0, "low": 1, "medium": 2, "high": 3}


# Set by run_diagnosis_eval.py --strip-tap-details to run the same cases without them.
STRIP_TAP_DETAILS = False
# Set by run_diagnosis_eval.py --ablation verified_pipeline.
VERIFIER = False
CRITIC_ENABLED = True
# Set by run_diagnosis_eval.py --ablation handoff_pipeline.
HANDOFF = False


def MemoryAnalysisRepository(case):
    """The app's in-memory repository, filled from an eval case."""
    return _MemoryAnalysisRepository(
        english_text=case.get("english_text", case["text"]),
        redacted_source_text=case["text"],
        language=case["language"],
        # Cases without tap details behave exactly as before.
        tap_details=None if STRIP_TAP_DETAILS else case.get("tap_details"),
    )


class RecordingClassifier:
    def __init__(self, inner):
        self.inner = inner
        self.result = None
        self.failure = None

    async def classify(self, **kwargs):
        try:
            self.result = await self.inner.classify(**kwargs)
            return self.result
        except Exception as error:
            self.failure = _error_code(error)
            raise


class RecordingSeverityAssessor:
    def __init__(self, inner):
        self.inner = inner
        self.results = []
        self.failures = []

    async def assess(self, **kwargs):
        try:
            result = await self.inner.assess(**kwargs)
            self.results.append({
                "severity": result.severity,
                "confidence": float(result.confidence),
                "factor_values": result.factors.values_only(),
            })
            return result
        except Exception as error:
            self.failures.append(_error_code(error))
            raise


class RecordingReviewer:
    def __init__(self, inner):
        self.inner = inner
        self.results = []
        self.failure = None

    async def review(self, **kwargs):
        try:
            result = await self.inner.review(**kwargs)
            self.results.append(result.model_dump(mode="json"))
            return result
        except Exception as error:
            self.failure = _error_code(error)
            raise


class RecordingReviser:
    def __init__(self, inner):
        self.inner = inner
        self.reason_codes = []
        self.failure = None

    async def revise(self, **kwargs):
        self.reason_codes.append(kwargs["critique"].reason_code)
        try:
            return await self.inner.revise(**kwargs)
        except Exception as error:
            self.failure = _error_code(error)
            raise


class RecordingJobLogger:
    def __init__(self):
        self.failure_code = None

    def info(self, _message, *args, **kwargs):
        return None

    def warning(self, message, *args, **kwargs):
        # Matched by prefix: the message also carries the case priority.
        if message.startswith("incident_analysis_job_failed report_id=%s code=%s "):
            self.failure_code = args[1]


def _error_code(error):
    code = getattr(error, "code", None)
    if isinstance(code, str) and code.isidentifier():
        return code
    return type(error).__name__


def _safe_analysis(analysis):
    if analysis is None:
        return None
    return {
        "incident_type": analysis.incident_type,
        "severity": analysis.severity,
        "confidence": float(analysis.confidence),
        "red_flags": list(analysis.red_flags),
    }


def _load_cases():
    cases = []
    with CASE_FILE.open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if line.strip():
                try:
                    case = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(f"Invalid JSONL at line {line_number}") from error
                cases.append(case)
    if not 30 <= len(cases) <= 40:
        raise ValueError(f"Expected 30-40 cases, found {len(cases)}")
    if len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Evaluation case IDs must be unique")
    return cases


def _input_arguments(repository):
    return {
        "english_text": repository.report.english_text,
        "redacted_source_text": repository.report.redacted_source_text,
        "subject": repository.report.subject,
        "time_period": repository.report.time_period,
    }


def _prediction(analysis, text=None, source_text=None):
    analysis = apply_garbage_confidence_safeguard(analysis, text, source_text)
    escalated, priority, reason, final_severity = escalation_decision(analysis)
    return {
        "incident_type": analysis.incident_type,
        "severity": final_severity,
        "confidence": float(analysis.confidence),
        "escalated": escalated,
        "review": False,
        "priority": priority,
        "reason": reason,
    }


async def _run_handoff(case, build_job, repository):
    """Run the job as the report graph's Incident Analysis node, with Integrity's one-round
    handoff. Returns the repository of the last analysis run and what the handoff did."""
    analysis_node = IncidentAnalysisNode(build_job, input_for=lambda _record: AnalysisInput(
        english_text=repository.report.english_text,
        redacted_source_text=repository.report.redacted_source_text,
        language=repository.report.language,
        tap_details=repository.report.tap_details,
    ))
    # No report history in the eval: duplicate and spam checks are not run.
    graph = build_report_graph(analysis_node, IntegrityAgent(history_loader=None))
    record = CaseRecord(id=case["id"], country="lk", region="western", report=ReportRecord(
        id=case["id"], country="lk", region="western", redacted_text=case["text"]))
    state = await asyncio.to_thread(graph.invoke, {"case": record})
    analyses = [message.content for message in state.get("messages", []) if message.sender == "incident_analysis"]
    final = state["case"]
    revisions = state.get("analysis_revisions", 0)
    handoff = {
        "reanalysis_requested": revisions > 0 or bool(final.integrity and final.integrity.request_reanalysis),
        "reason": state.get("reanalysis_reason"),
        "revised": revisions == 1,
        "integrity_reasons": list(final.integrity.reasons) if final.integrity else [],
        "still_disagrees_after_revision": bool(
            revisions and final.integrity and final.integrity.request_reanalysis),
        "first_missing_details": list(analyses[0].missing_details) if analyses else [],
        "final_missing_details": list(final.incident_analysis.missing_details) if final.incident_analysis else [],
        "final_needs_follow_up": bool(final.incident_analysis and final.incident_analysis.needs_follow_up),
    }
    return analysis_node.last_run.get(case["id"], repository), handoff


def _collect_failure_codes(classifier, assessor, reviewer, reviser):
    codes = []
    if classifier.failure:
        codes.append(classifier.failure)
    codes.extend(assessor.failures)
    if reviewer.failure:
        codes.append(reviewer.failure)
    if reviser.failure:
        codes.append(reviser.failure)
    return list(dict.fromkeys(codes))


async def _run_case_once(case, variant, settings):
    repository = MemoryAnalysisRepository(case)
    classifier = RecordingClassifier(GroqIncidentAnalysisClassifier(settings))
    assessor = RecordingSeverityAssessor(GroqSeverityAssessor(settings))
    reviewer = RecordingReviewer(GroqIncidentAnalysisReviewer(settings))
    reviser = RecordingReviser(GroqIncidentAnalysisReviser(settings))
    verifier = RecordingClassifier(GroqSecondOpinionClassifier(settings)) if VERIFIER else None
    predicted = None
    handoff = None
    failure_codes = []
    job_logger = None

    try:
        if variant == "classifier_only":
            result = await classifier.classify(**_input_arguments(repository))
            predicted = _prediction(result, repository.report.english_text,
                                    repository.report.redacted_source_text)
        elif variant == "classifier_assessor":
            result = await classifier.classify(**_input_arguments(repository))
            assessment = await assessor.assess(
                report_text=repository.report.redacted_source_text,
                incident_type=result.incident_type,
                red_flags=list(result.red_flags),
            )
            predicted = _prediction(result.model_copy(update={
                "severity": assessment.severity,
            }), repository.report.english_text, repository.report.redacted_source_text)
        else:
            job_logger = RecordingJobLogger()

            def build_job(repository):
                return IncidentAnalysisJob(
                    repository,
                    classifier,
                    reviewer,
                    reviser,
                    severity_assessor=assessor,
                    model_id=settings.groq_translation_model,
                    tool_runner=None,
                    severity_self_consistency_threshold=(
                        settings.report_severity_self_consistency_threshold
                    ),
                    severity_self_consistency_runs=(
                        settings.report_severity_self_consistency_runs
                    ),
                    severity_assessor_timeout_seconds=(
                        settings.report_severity_assessor_timeout_seconds
                    ),
                    provider_call_timeout_seconds=(
                        settings.groq_total_deadline_seconds
                    ),
                    logger=job_logger,
                    # Passed only when changed, so older job signatures still run.
                    **({"verifier": verifier} if verifier is not None else {}),
                    **({} if CRITIC_ENABLED else {"critic_enabled": False}),
                )

            if HANDOFF:
                repository, handoff = await _run_handoff(case, build_job, repository)
            else:
                await build_job(repository)(uuid4(), "lk", "western")
            if repository.completed is not None:
                complete = repository.completed
                # A disagreement sends the report to a person at standard
                # priority; that is a review, not an urgent escalation.
                review = complete["reason"] == "reviewer_disagreement"
                predicted = {
                    "incident_type": complete["analysis"]["incident_type"],
                    "severity": complete["analysis"]["severity"],
                    "confidence": float(complete["analysis"]["confidence"]),
                    "escalated": complete["escalate"] and not review,
                    "review": review,
                    "priority": complete["priority"],
                    "reason": complete["reason"],
                }
            elif job_logger.failure_code:
                failure_codes.append(job_logger.failure_code.upper())
    except Exception as error:
        failure_codes.append(_error_code(error))

    failure_codes.extend(_collect_failure_codes(
        classifier, assessor, reviewer, reviser,
    ))
    if predicted is None and not failure_codes:
        failure_codes.append("ANALYSIS_FAILED")
    return {
        "predicted": predicted,
        "handoff": handoff,
        "classifier": _safe_analysis(classifier.result),
        "verifier": _safe_analysis(verifier.result) if verifier is not None else None,
        "severity_assessments": assessor.results,
        "reviews": reviewer.results,
        "revision_reason_codes": reviser.reason_codes,
        "failure_reason_codes": list(dict.fromkeys(failure_codes)),
        "human_review_priority": (
            repository.failed_priority
            if predicted is None and repository.failed else None
        ),
    }


def _aggregate_calls(call_summaries):
    calls = [
        call
        for summary in call_summaries
        for call in summary["calls"]
    ]
    return {
        "call_count": len(calls),
        "prompt_tokens": sum(call["prompt_tokens"] for call in calls),
        "completion_tokens": sum(call["completion_tokens"] for call in calls),
        "total_tokens": sum(call["total_tokens"] for call in calls),
        "calls": calls,
    }


async def _run_case(case, variant, settings, case_retries):
    attempt_failures = []
    call_summaries = []
    last_result = None
    attempt_count = 0
    for attempt_count in range(1, case_retries + 2):
        with collect_groq_call_telemetry() as telemetry:
            last_result = await _run_case_once(case, variant, settings)
        call_summaries.append(telemetry.summary())
        if last_result["predicted"] is not None:
            break
        attempt_failures.extend(last_result["failure_reason_codes"])
        if attempt_count <= case_retries:
            delay = min(8.0, 0.5 * (2 ** (attempt_count - 1)))
            await asyncio.sleep(random.uniform(0.0, delay))

    return {
        "id": case["id"],
        "expected": case["expected"],
        "predicted": last_result["predicted"],
        "completed": last_result["predicted"] is not None,
        "attempt_count": attempt_count,
        "attempt_failure_reason_codes": list(dict.fromkeys(attempt_failures)),
        "failure_reason_codes": (
            [] if last_result["predicted"] is not None
            else last_result["failure_reason_codes"]
        ),
        "human_review_priority": last_result["human_review_priority"],
        "handoff": last_result["handoff"],
        "classifier": last_result["classifier"],
        "verifier": last_result["verifier"],
        "severity_assessments": last_result["severity_assessments"],
        "reviews": last_result["reviews"],
        "revision_reason_codes": last_result["revision_reason_codes"],
        "call_metrics": _aggregate_calls(call_summaries),
    }


def _metrics(cases, results):
    by_id = {result["id"]: result for result in results}
    completed_cases = [
        (case, by_id[case["id"]])
        for case in cases
        if by_id[case["id"]]["completed"]
    ]
    count = len(completed_cases)
    field_metrics = {}
    for field in ("incident_type", "severity", "escalated"):
        correct = sum(
            result["predicted"][field] == case["expected"][field]
            for case, result in completed_cases
        )
        field_metrics[field] = {
            "correct": correct,
            "total": count,
            "accuracy": correct / count if count else None,
        }

    confusion = {
        expected: {predicted: 0 for predicted in SEVERITY_ORDER}
        for expected in SEVERITY_ORDER
    }
    under_severity = 0
    true_positive = false_positive = false_negative = 0
    for case, result in completed_cases:
        expected_severity = case["expected"]["severity"]
        predicted_severity = result["predicted"]["severity"]
        confusion[expected_severity][predicted_severity] += 1
        if (
            expected_severity in {"low", "medium", "high"}
            and SEVERITY_RANK[predicted_severity] < SEVERITY_RANK[expected_severity]
        ):
            under_severity += 1

        expected_escalated = case["expected"]["escalated"]
        predicted_escalated = result["predicted"]["escalated"]
        if predicted_escalated and expected_escalated:
            true_positive += 1
        elif predicted_escalated:
            false_positive += 1
        elif expected_escalated:
            false_negative += 1

    # A job that fails after starting opens an officer case (fail closed).
    # It is reported separately, never as a wrong answer: it counts as
    # escalated to a human, at the priority the case was opened with.
    # Provider rate limits are an eval-quota failure, not an analysis outcome,
    # so those cases are left out here as well as from accuracy.
    human_review_cases = [
        (case, by_id[case["id"]])
        for case in cases
        if not by_id[case["id"]]["completed"]
        and by_id[case["id"]].get("human_review_priority") is not None
        and "RATE_LIMITED" not in by_id[case["id"]].get("failure_reason_codes", [])
    ]
    human_review = {
        "count": len(human_review_cases),
        "high_priority": sum(
            result["human_review_priority"] == "high"
            for _, result in human_review_cases
        ),
        "standard_priority": sum(
            result["human_review_priority"] == "standard"
            for _, result in human_review_cases
        ),
        "expected_escalated": sum(
            case["expected"]["escalated"] for case, _ in human_review_cases
        ),
        # Reports that should escalate but sit in the standard queue.
        "expected_escalated_at_standard_priority": sum(
            case["expected"]["escalated"]
            and result["human_review_priority"] == "standard"
            for case, result in human_review_cases
        ),
        "case_ids": [case["id"] for case, _ in human_review_cases],
    }
    # Verifier: reports sent to a person because the agents disagreed, and
    # reports that should escalate but reached nobody (neither escalated nor reviewed).
    reviewed = [(case, result) for case, result in completed_cases if result["predicted"].get("review")]
    verifier = {
        "review_count": len(reviewed),
        "review_case_ids": [case["id"] for case, _ in reviewed],
        "unsafe_miss_count": sum(
            case["expected"]["escalated"]
            and not result["predicted"]["escalated"]
            and not result["predicted"].get("review")
            for case, result in completed_cases
        ),
    }
    # Integrity -> Incident Analysis handoff (handoff_pipeline only).
    handed = [(case, result) for case, result in completed_cases if result.get("handoff")]
    handoff = None
    if handed:
        handoff = {
            "reanalysis_requested": sum(result["handoff"]["reanalysis_requested"] for _, result in handed),
            "revised": sum(result["handoff"]["revised"] for _, result in handed),
            "revised_case_ids": [case["id"] for case, result in handed if result["handoff"]["revised"]],
            "still_disagrees_after_revision": sum(
                result["handoff"]["still_disagrees_after_revision"] for _, result in handed),
            "missing_details_changed": sum(
                result["handoff"]["first_missing_details"] != result["handoff"]["final_missing_details"]
                for _, result in handed),
        }
    with_human_tp = true_positive + human_review["expected_escalated"]
    with_human_fp = false_positive + (
        human_review["count"] - human_review["expected_escalated"]
    )

    return {
        "completed_case_count": count,
        "field_accuracy": field_metrics,
        "severity_confusion_matrix": confusion,
        "under_severity_error_count": under_severity,
        "escalation": _escalation_counts(
            true_positive, false_positive, false_negative,
        ),
        "human_review": human_review,
        "verifier": verifier,
        "handoff": handoff,
        "escalation_including_human_review": {
            "case_count": count + human_review["count"],
            **_escalation_counts(with_human_tp, with_human_fp, false_negative),
        },
    }


def _escalation_counts(true_positive, false_positive, false_negative):
    return {
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "precision": (
            true_positive / (true_positive + false_positive)
            if true_positive + false_positive else None
        ),
        "recall": (
            true_positive / (true_positive + false_negative)
            if true_positive + false_negative else None
        ),
    }


def _variant_payload(variant, cases, results, settings, case_retries):
    completed = sum(result["completed"] for result in results)
    call_metrics = _aggregate_calls([
        result["call_metrics"] for result in results
    ])
    failed_cases = [
        {
            "id": result["id"],
            "attempts": result["attempt_count"],
            "reason_codes": result["failure_reason_codes"],
        }
        for result in results
        if not result["completed"]
    ]
    return {
        "variant": variant,
        "status": "completed",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "primary_model": settings.groq_translation_model,
        "fallback_model": settings.groq_fallback_model,
        "case_count": len(cases),
        "completed_jobs": completed,
        "failed_jobs": len(failed_cases),
        "case_retries": case_retries,
        "provider_config": {
            "max_attempts": settings.groq_max_attempts,
            "total_deadline_seconds": settings.groq_total_deadline_seconds,
            "requests_per_minute": settings.groq_requests_per_minute,
            "burst_capacity": settings.groq_burst_capacity,
            "provider_call_timeout_seconds": settings.groq_total_deadline_seconds,
            "severity_assessor_timeout_seconds": (
                settings.report_severity_assessor_timeout_seconds
            ),
        },
        "metrics": _metrics(cases, results),
        "call_metrics": {
            "call_count": call_metrics["call_count"],
            "prompt_tokens": call_metrics["prompt_tokens"],
            "completion_tokens": call_metrics["completion_tokens"],
            "total_tokens": call_metrics["total_tokens"],
        },
        "failed_cases": failed_cases,
        "results": results,
    }


def _format_percent(value):
    return "N/A" if value is None else f"{value:.1%}"


def _comparison_markdown(payloads):
    lines = [
        "# Incident Analysis Eval Variants",
        "",
        f"Cases per variant: {payloads[0]['case_count']}",
        "",
        "| Variant | Completed | Failed | Human review (high/standard) | Type accuracy | Severity accuracy | Escalation accuracy | Under-severity | Escalation precision | Escalation recall | Recall incl. human review | Calls | Tokens |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for payload in payloads:
        metrics = payload["metrics"]
        escalation = metrics["escalation"]
        human_review = metrics["human_review"]
        lines.append(
            f"| {payload['variant']} | {payload['completed_jobs']} | "
            f"{payload['failed_jobs']} | "
            f"{human_review['count']} ({human_review['high_priority']}/"
            f"{human_review['standard_priority']}) | "
            f"{_format_percent(metrics['field_accuracy']['incident_type']['accuracy'])} | "
            f"{_format_percent(metrics['field_accuracy']['severity']['accuracy'])} | "
            f"{_format_percent(metrics['field_accuracy']['escalated']['accuracy'])} | "
            f"{metrics['under_severity_error_count']} | "
            f"{_format_percent(escalation['precision'])} | "
            f"{_format_percent(escalation['recall'])} | "
            f"{_format_percent(metrics['escalation_including_human_review']['recall'])} | "
            f"{payload['call_metrics']['call_count']} | "
            f"{payload['call_metrics']['total_tokens']} |"
        )
    for payload in payloads:
        confusion = payload["metrics"]["severity_confusion_matrix"]
        lines.extend([
            "",
            f"## {payload['variant']} severity confusion matrix",
            "",
            "| Expected \\\\ Predicted | " + " | ".join(SEVERITY_ORDER) + " |",
            "|---|" + "---:|" * len(SEVERITY_ORDER),
        ])
        for expected in SEVERITY_ORDER:
            values = " | ".join(
                str(confusion[expected][predicted])
                for predicted in SEVERITY_ORDER
            )
            lines.append(f"| {expected} | {values} |")
    lines.extend(["", "Failed case IDs and fixed reason codes are listed in each variant JSON.", ""])
    return "\n".join(lines)


# Cases in a row refused for rate limits before a run gives up, to keep the
# remaining allowance.
RATE_LIMIT_STOP = 3


def _not_run(case):
    return {
        "id": case["id"], "expected": case["expected"], "predicted": None, "completed": False,
        "attempt_count": 0, "attempt_failure_reason_codes": [], "failure_reason_codes": ["NOT_RUN"],
        "classifier": None, "severity_assessments": [], "reviews": [], "revision_reason_codes": [],
        "call_metrics": _aggregate_calls([]),
    }


def _completed_results(variant):
    """Finished cases of the saved run, for --resume."""
    path = EVIDENCE_DIR / f"analysis_eval_{variant}.json"
    if not path.exists():
        return {}
    saved = json.loads(path.read_text(encoding="utf-8"))
    return {result["id"]: result for result in saved["results"] if result["completed"]}


async def _run_variant(cases, variant, settings, case_retries, resume=False):
    kept = _completed_results(variant) if resume else {}
    results = []
    refused = 0
    for case in cases:
        if case["id"] in kept:
            results.append(kept[case["id"]])
            continue
        if refused >= RATE_LIMIT_STOP:
            results.append(_not_run(case))
            continue
        result = await _run_case(case, variant, settings, case_retries)
        results.append(result)
        refused = refused + 1 if "RATE_LIMITED" in result["failure_reason_codes"] else 0
        print(f"{variant} {len(results)}/{len(cases)} {case['id']} "
              f"{'done' if result['completed'] else result['failure_reason_codes']}", file=sys.stderr, flush=True)
    return _variant_payload(variant, cases, results, settings, case_retries)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--variants",
        choices=("all", *VARIANTS),
        default="all",
        help="Run all three variants or just one selected variant.",
    )
    parser.add_argument(
        "--case-retries",
        type=int,
        default=1,
        help="Retry failed cases this many times after their initial attempt.",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Keep the finished cases of the saved run and run only the others.",
    )
    args = parser.parse_args()
    if args.case_retries < 0 or args.case_retries > 5:
        parser.error("--case-retries must be between 0 and 5")

    cases = _load_cases()
    settings = get_settings()
    variants = VARIANTS if args.variants == "all" else (args.variants,)
    payloads = []
    if not settings.groq_api_key:
        for variant in variants:
            payloads.append({
                "variant": variant,
                "status": "unverified",
                "reason": "GROQ_API_KEY is missing; no live jobs were run.",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "primary_model": settings.groq_translation_model,
                "fallback_model": settings.groq_fallback_model,
                "case_count": len(cases),
                "completed_jobs": 0,
                "failed_jobs": 0,
                "case_retries": args.case_retries,
                "metrics": _metrics([], []),
                "call_metrics": {
                    "call_count": 0,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                    "total_tokens": 0,
                },
                "failed_cases": [],
                "results": [],
            })
    else:
        for variant in variants:
            payload = asyncio.run(_run_variant(
                cases,
                variant,
                settings,
                args.case_retries,
                args.resume,
            ))
            payloads.append(payload)

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    for payload in payloads:
        path = EVIDENCE_DIR / f"analysis_eval_{payload['variant']}.json"
        path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )
    comparison_path = EVIDENCE_DIR / "analysis_eval_comparison.md"
    comparison_path.write_text(_comparison_markdown(payloads), encoding="utf-8")
    print(json.dumps({
        "variants": [{
            "variant": payload["variant"],
            "status": payload["status"],
            "completed_jobs": payload["completed_jobs"],
            "failed_jobs": payload["failed_jobs"],
            "metrics": payload["metrics"],
        } for payload in payloads],
        "comparison": str(comparison_path),
    }, indent=2))


if __name__ == "__main__":
    main()
