"""Owner C: the live report pipeline. Reads one report, runs the report graph, saves the result.

For each new report and each tap-details re-run:

1. Claim the analysis generation and read the report once (ReportAnalysisRepository).
2. Run build_report_graph: Incident Analysis (the production analysis job, its results held
   in memory) -> Integrity -> at most one revision -> Integrity again -> decision.
   Nothing is saved inside the graph.
3. Save only the final analysis, through the same database functions as the analysis job,
   so the officer case (escalation rule, priority, failed-analysis case) is the job's own.
4. After that save succeeds, record Integrity's graph result so the backup Integrity
   worker skips the report (migration 018). Without 018 this fails quietly and the
   worker checks the report as before.
5. Log each handoff as fixed fields only: never report text, summaries or identity.
6. Store the same handoffs, with the graph's outcome, on the saved analysis (migration 023,
   report_analyses.agent_trace), so a report's trace outlives the server log (claim c3).
   Before 023 this fails quietly and only the log has them.

If the graph itself breaks before any analysis finished, the plain analysis job runs on
the same claim, so a report is never lost to an orchestration error.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from uuid import UUID

from app.agents.incident_analysis.job import build_incident_analysis_job, run_incident_analysis_job
from app.agents.incident_analysis.memory_repository import MemoryAnalysisRepository
from app.agents.incident_analysis.node import AnalysisInput, IncidentAnalysisNode
from app.agents.incident_analysis.schemas import IncidentAnalysisOutput as FullAnalysis
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.jobs import record_graph_check
from app.agents.orchestrator.graphs import build_report_graph
from app.core.config import get_settings
from app.modules.reports.repository import ReportAnalysisRepository, ReportRepositoryError
from app.shared.schemas.case_record import CaseRecord, ReportRecord
from app.shared.schemas.report_agent_trace import AnalysisStep, IntegrityStep, ReportAgentTrace

_LOG = logging.getLogger("safestep.report_graph")
_CODE = re.compile(r"[A-Za-z0-9_]{1,64}")
_EVIDENCE = frozenset({"insufficient", "limited", "sufficient"})
# Someone else's newer run or a withdrawal: nothing to save, nothing to report.
_QUIET = frozenset({"report_withdrawn", "analysis_superseded"})
_SAVED_FIELDS = ("escalate", "priority", "reason", "prompt_version", "model_id", "severity_review_trace")


class _ClaimedRepository:
    """The real repository, with the claim this pipeline already took (fallback path)."""

    def __init__(self, repository, claim):
        self._repository, self._claim = repository, claim

    def start_report_analysis(self, report_id, country, region):
        return self._claim

    def __getattr__(self, name):
        return getattr(self._repository, name)


async def run_report_analysis(report_id: UUID, country: str, region: str) -> None:
    """Entry point for new reports, tap-details re-runs and the stale-analysis sweep."""
    if get_settings().report_graph_enabled:
        await run_report_graph(report_id, country, region)
    else:
        await run_incident_analysis_job(report_id, country, region)
    # Once the analysis has completed: ask about what it found missing (round 1, once).
    try:
        from app.agents.incident_analysis.followup_questions import issue_followup_questions
        await issue_followup_questions(report_id, country, region)
    except Exception:
        _LOG.warning("followup_questions_failed report_id=%s", str(report_id))


async def run_report_graph(
    report_id: UUID,
    country: str,
    region: str,
    *,
    repository: ReportAnalysisRepository | None = None,
    job_factory: Callable = build_incident_analysis_job,
    integrity_agent_factory: Callable[[], IntegrityAgent] = IntegrityAgent,
    record_check: Callable = record_graph_check,
    logger=None,
) -> str:
    """Run one report through the graph. Returns a fixed outcome code, for logs and tests."""
    log = logger if logger is not None else _LOG
    repo = repository if repository is not None else ReportAnalysisRepository()
    rid = str(report_id)

    try:
        claim = await asyncio.to_thread(repo.start_report_analysis, report_id, country, region)
    except Exception as error:
        log.warning("report_graph_not_started report_id=%s code=%s", rid, _code(error))
        return "not_started"
    if claim.state != "pending":
        return "already_done"
    token = claim.generation_token

    try:
        report = await asyncio.to_thread(repo.get_report_analysis_input, report_id, country, region)
    except Exception as error:
        if _code(error) in _QUIET:
            return "withdrawn"
        return await _fail(repo, log, report_id, country, region, token, "standard", "read_failed")

    runs: list[MemoryAnalysisRepository] = []

    def build_job(memory_repository: MemoryAnalysisRepository):
        runs.append(memory_repository)
        return job_factory(memory_repository, country)

    inputs = AnalysisInput(
        english_text=report.english_text,
        redacted_source_text=report.redacted_source_text,
        subject=report.subject,
        time_period=report.time_period,
        language=report.language,
        tap_details=report.tap_details,
        previous=None if report.previous is None else report.previous.model_dump(mode="json"),
        reporter_answers=tuple(getattr(report, "reporter_answers", None) or ()),
    )
    node = IncidentAnalysisNode(build_job, input_for=lambda _case: inputs)
    # Integrity reads the same redacted text its backup worker reads, so duplicate history lines up.
    case = CaseRecord(id=rid, country=country, region=region, report=ReportRecord(
        id=rid, country=country, region=region, redacted_text=report.redacted_source_text))

    state = None
    try:
        graph = build_report_graph(node, integrity_agent_factory())
        state = await asyncio.to_thread(graph.invoke, {"case": case})
    except Exception:
        log.warning("report_graph_failed report_id=%s analysis_runs=%d", rid, len(runs))

    completed = next((run for run in reversed(runs) if run.completed is not None), None)
    if completed is None and state is None and not any(run.failed or run.restored for run in runs):
        # The graph broke before any analysis finished: run the plain job on this claim.
        log.warning("report_graph_fallback_to_job report_id=%s", rid)
        await job_factory(_ClaimedRepository(repo, claim), country)(report_id, country, region)
        return "fallback_job"

    steps = []
    if state is not None:
        try:  # The trace must never stop the save.
            steps = _handoff_steps(state)
        except Exception:
            log.warning("report_graph_steps_unreadable report_id=%s", rid)
    _log_handoffs(log, rid, steps)

    if completed is not None:
        outcome = await _save(repo, log, report_id, country, region, token, completed,
                              restorable=report.previous is not None)
    elif any(run.restored for run in runs):
        outcome = await _restore_or_fail(repo, log, report_id, country, region, token, "standard")
    else:
        priority = "high" if any(run.failed_priority == "high" for run in runs) else "standard"
        outcome = await _fail(repo, log, report_id, country, region, token, priority, "analysis_failed")
        if outcome == "failed" and any(run.retryable for run in runs):
            await _mark_retryable(repo, log, report_id, country, region, token)

    final = state["case"] if state is not None else None
    saved = completed.completed if completed is not None else {}
    recorded = trace_recorded = False
    if outcome == "saved" and state is not None:
        recorded = await _record_integrity(record_check, log, rid, state, token)
        if steps:
            trace_recorded = await _record_trace(repo, log, report_id, country, region, token,
                                                 steps, state, saved, recorded)

    log.info(
        "report_graph_completed report_id=%s outcome=%s revisions=%d reanalysis_reason=%s "
        "urgent_revision_skipped=%s evidence_quality=%s decision=%s escalate=%s priority=%s "
        "case_reason=%s integrity_recorded=%s trace_recorded=%s",
        rid, outcome,
        state.get("analysis_revisions", 0) if state else 0,
        (state or {}).get("reanalysis_reason") or "none",
        bool(state and state.get("urgent_revision_skipped")),
        final.evidence_quality if final else "none",
        final.decision if final else "none",
        bool(saved.get("escalate")), saved.get("priority") or "none", saved.get("reason") or "none",
        recorded, trace_recorded,
    )
    return outcome


async def _save(repo, log, report_id, country, region, token, run: MemoryAnalysisRepository, *,
                restorable: bool) -> str:
    """Save the final run exactly as the analysis job would have saved it."""
    analysis = FullAnalysis.model_validate(run.completed_output)
    saved = {field: run.completed[field] for field in _SAVED_FIELDS}
    try:
        await asyncio.to_thread(
            repo.complete_report_analysis, report_id, country, region, token, analysis, **saved)
    except Exception as error:
        if _code(error) in _QUIET:
            return "withdrawn"
        # As in the job: keep an earlier result, otherwise open the failed-analysis case.
        priority = "high" if saved["priority"] == "high" else "standard"
        if restorable:
            return await _restore_or_fail(repo, log, report_id, country, region, token, priority)
        return await _fail(repo, log, report_id, country, region, token, priority, "save_failed")
    if analysis.referral_categories or analysis.referral_resource_ids or analysis.legal_source_ids:
        try:
            await asyncio.to_thread(
                repo.save_report_analysis_references, report_id, country, region, token,
                referral_categories=analysis.referral_categories,
                referral_resource_ids=analysis.referral_resource_ids,
                legal_source_ids=analysis.legal_source_ids,
            )
        except Exception:
            log.warning("report_graph_referral_save_failed report_id=%s", str(report_id))
    return "saved"


async def _restore_or_fail(repo, log, report_id, country, region, token, priority) -> str:
    try:
        if await asyncio.to_thread(repo.restore_report_analysis, report_id, country, region, token):
            return "restored"
    except Exception as error:
        if _code(error) in _QUIET:
            return "withdrawn"
    return await _fail(repo, log, report_id, country, region, token, priority, "restore_failed")


async def _fail(repo, log, report_id, country, region, token, priority, code) -> str:
    """Open the failed-analysis officer case, as the analysis job does."""
    try:
        await asyncio.to_thread(repo.fail_report_analysis, report_id, country, region, token, priority)
    except Exception as error:
        if _code(error) in _QUIET:
            return "withdrawn"
        log.warning("report_graph_fail_save_failed report_id=%s", str(report_id))
    log.warning("report_graph_analysis_failed report_id=%s code=%s priority=%s", str(report_id), code, priority)
    return "failed"


async def _mark_retryable(repo, log, report_id, country, region, token) -> None:
    """The failure had a temporary cause: let the sweep retry it (migration 020). Best effort."""
    try:
        await asyncio.to_thread(repo.mark_report_analysis_retryable, report_id, country, region, token)
    except Exception:
        log.warning("report_graph_retryable_mark_failed report_id=%s", str(report_id))
        return
    log.info("report_graph_failure_retryable report_id=%s", str(report_id))


async def _record_integrity(record_check, log, rid: str, state: dict, token) -> bool:
    checks = [message for message in state.get("messages", []) if message.sender == "integrity"]
    decision = state.get("report_integrity_decision")
    if not checks or decision is None:
        return False
    try:
        return bool(await asyncio.to_thread(record_check, checks[-1], decision, token))
    except Exception:
        # Before migration 018, or a database error: the backup worker checks the report.
        log.warning("report_graph_integrity_not_recorded report_id=%s", rid)
        return False


def _handoff_steps(state: dict) -> list[AnalysisStep | IntegrityStep]:
    """Each agent message as fixed fields, in order. No summary or report text."""
    seen = {"incident_analysis": 0, "integrity": 0}
    names = {"incident_analysis": ("analyse", "revise"), "integrity": ("check", "recheck")}
    steps: list[AnalysisStep | IntegrityStep] = []
    for number, message in enumerate(state.get("messages", []), 1):
        sender = message.sender
        if sender not in seen:
            continue
        kind = names[sender][min(seen[sender], 1)]
        seen[sender] += 1
        out = message.content
        if sender == "incident_analysis":
            steps.append(AnalysisStep(
                step=number, kind=kind, severity=out.severity, incident_type=_code_or_none(out.incident_type),
                needs_follow_up=out.needs_follow_up, missing=list(out.missing_details),
                latency_ms=message.latency_ms))
        else:
            steps.append(IntegrityStep(
                step=number, kind=kind, passed=out.passed, evidence_quality=out.evidence_quality,
                request_reanalysis=out.request_reanalysis,
                reasons=[code for code in out.reasons if _CODE.fullmatch(code)],
                latency_ms=message.latency_ms))
    return steps


def _log_handoffs(log, rid: str, steps: list[AnalysisStep | IntegrityStep]) -> None:
    """One fixed-field line per agent message, in order. No summary or report text."""
    for step in steps:
        if isinstance(step, AnalysisStep):
            log.info(
                "report_graph_step report_id=%s step=%d kind=%s agent=incident_analysis severity=%s "
                "incident_type=%s needs_follow_up=%s missing=%s latency_ms=%.3f",
                rid, step.step, step.kind, step.severity, step.incident_type or "none", step.needs_follow_up,
                ",".join(step.missing) or "none", step.latency_ms,
            )
        else:
            log.info(
                "report_graph_step report_id=%s step=%d kind=%s agent=integrity passed=%s "
                "evidence_quality=%s request_reanalysis=%s reasons=%s latency_ms=%.3f",
                rid, step.step, step.kind, step.passed, step.evidence_quality or "none", step.request_reanalysis,
                ",".join(step.reasons) or "none", step.latency_ms,
            )


def _agent_trace(steps, state: dict, saved: dict, integrity_recorded: bool) -> ReportAgentTrace:
    """The stored record of one saved run: the handoffs, then the graph's and the rules' outcome."""
    final = state["case"]
    return ReportAgentTrace(
        steps=steps,
        revisions=state.get("analysis_revisions", 0),
        reanalysis_reason=_code_or_none(state.get("reanalysis_reason")),
        urgent_revision_skipped=bool(state.get("urgent_revision_skipped")),
        evidence_quality=final.evidence_quality if final.evidence_quality in _EVIDENCE else None,
        decision=final.decision,
        escalate=bool(saved.get("escalate")),
        priority=saved.get("priority") or None,
        case_reason=_code_or_none(saved.get("reason")),
        integrity_recorded=integrity_recorded,
    )


async def _record_trace(repo, log, report_id, country, region, token, steps, state, saved, integrity_recorded) -> bool:
    """Best effort: before migration 023, or on a database error, the log still has every step."""
    try:
        trace = _agent_trace(steps, state, saved, integrity_recorded)
        return bool(await asyncio.to_thread(
            repo.record_report_agent_trace, report_id, country, region, token, trace))
    except Exception:
        log.warning("report_graph_trace_not_recorded report_id=%s", str(report_id))
        return False


def _code_or_none(value) -> str | None:
    return value if isinstance(value, str) and _CODE.fullmatch(value) else None


def _code(error: Exception) -> str:
    return error.code if isinstance(error, ReportRepositoryError) else "repository_unavailable"
