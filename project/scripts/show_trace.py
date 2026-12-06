"""Print how the agents handed a case to each other, in order. Dev and demo only.

The officer console hides agent traces on purpose (privacy claim c13). This script is for the
team and the judges: it shows who sent what, the audit verdict and any revision.

From project/:

    # A journey's route advice: Route Risk drafts, Integrity audits, one revision at most
    python scripts/show_trace.py journey --latest
    python scripts/show_trace.py journey <case_id>
    python scripts/show_trace.py journey --file samples/route-walk/agent-trace.json   # offline

    # A report: the report graph (analysis, Integrity's check, at most one revision, decision),
    # the analysis stages, the officer case and officer actions
    python scripts/show_trace.py report --latest
    python scripts/show_trace.py report SS-ABCD1234 --log backend.log

A report's handoffs between the agents are stored with its analysis (migration 023,
report_analyses.agent_trace) and printed from there. The stage-by-stage steps inside the analysis
(classifier, assessor, verifier) are only in the backend's log, so save that output while you demo:

    .venv/bin/python -m uvicorn main:app --port 8000 2>&1 | tee backend.log

Read-only. Uses the backend's own settings (SUPABASE_URL and SUPABASE_SECRET_KEY in .env).
Never prints report text, summaries, locations, officer reasons or account details.
"""

import argparse
import json
import re
import sys
import textwrap
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

WIDTH = 96
NAMES = {"orchestrator": "Orchestrator", "integrity": "Integrity", "route_risk": "Route Risk",
         "incident_analysis": "Incident Analysis"}


def _wrap(text: str, indent: str = "      ") -> list[str]:
    return textwrap.wrap(" ".join(text.split()), WIDTH, initial_indent=indent, subsequent_indent=indent) or [indent]


def _json(content: str) -> dict | None:
    try:
        value = json.loads(content)
    except (TypeError, ValueError):
        return None
    return value if isinstance(value, dict) else None


# --- Journeys -----------------------------------------------------------------------------------

def describe_journey(messages: list[dict], *, source: str | None = None, evidence: str | None = None) -> list[str]:
    """Turn the route graph's trace into numbered steps. Dispatches are folded into the reply."""
    lines: list[str] = []
    step = drafts = 0
    for message in messages:
        sender = message.get("sender", "?")
        if sender == "orchestrator":
            continue
        step += 1
        who = NAMES.get(sender, sender)
        took = f"  ({float(message.get('latency_ms') or 0):.0f} ms)"
        body = _json(message.get("content", "")) or {}
        if sender == "route_risk":
            drafts += 1
            kind = "drafted advice" if drafts == 1 else f"revised the advice (draft {drafts})"
            by = "model" if body.get("by_model") else "rules"
            lines.append(f"{step}. {who} {kind}, written by the {by}{took}")
            if body.get("recommended_route_id"):
                lines.append(f"      Recommends: {body['recommended_route_id']}")
            if body.get("model_failure"):
                lines.append(f"      Model draft not used: {body['model_failure']}")
            lines.extend(_wrap(f"“{body.get('advice', '')}”"))
        elif sender == "integrity" and body.get("verdict") == "assessed":
            lines.append(f"{step}. {who} checked the reported areas along the routes{took}")
            lines.append(f"      Evidence: {body.get('evidence_quality') or 'not given'}"
                         + (f"; {', '.join(body['reasons'])}" if body.get("reasons") else ""))
        elif sender == "integrity":
            target = f"draft {drafts}" if drafts else "the draft"
            if body.get("verdict") == "pass" or body.get("passed"):
                lines.append(f"{step}. {who} APPROVED {target}{took}")
            else:
                lines.append(f"{step}. {who} REJECTED {target} and sent it back{took}")
                if body.get("reasons"):
                    lines.append(f"      Why: {', '.join(body['reasons'])}")
                if body.get("required"):
                    lines.extend(_wrap(f"Fix asked for: {body['required']}"))
        else:
            lines.append(f"{step}. {who}{took}")
        lines.append("")
    revisions = max(drafts - 1, 0)
    shown = {"route_risk_agent": "the Route Risk agent's advice",
             # jobs.py: anything but an approved model draft is shown as advice built from the route data.
             "template": "advice built from the route data by rules (no approved model draft)"}.get(source or "")
    lines.append(f"Result: {drafts} draft(s), {revisions} revision(s) (the limit is 1)."
                 + (f" Shown to the traveller: {shown}." if shown else ""))
    if evidence:
        lines.append(f"Evidence quality along the routes: {evidence}.")
    return lines


def journey_from_file(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    messages = data.get("messages") or data.get("trace") or []
    return describe_journey(messages, source=data.get("source"), evidence=data.get("evidence_quality"))


def journey_from_db(db, case_id: str | None) -> list[str]:
    query = db.table("route_advice").select("case_id,status,source,evidence_quality,trace,created_at")
    query = query.eq("case_id", case_id) if case_id else query.order("created_at", desc=True)
    rows = query.limit(1).execute().data
    if not rows:
        return ["No route advice found" + (f" for case {case_id}." if case_id else ".")]
    row = rows[0]
    head = [f"Journey route advice, case {row['case_id']}  (status {row['status']}, {row['created_at']})", ""]
    if not row.get("trace"):
        return head + ["No agent messages are stored for this case yet (the advice may still be pending)."]
    return head + describe_journey(row["trace"], source=row.get("source"), evidence=row.get("evidence_quality"))


# --- Reports ------------------------------------------------------------------------------------

STAGES = {
    "assessor": "Severity assessor",
    "self_consistency": "Severity assessor, extra sample (low confidence)",
    "critic": "Severity critic",
    "reviser": "Severity reviser",
    "critic_after_revision": "Severity critic, checking the revision",
}
REASONS = {
    "initial_assessment": "first assessment",
    "parallel_sample": "another sample to check consistency",
    "challenge_ungrounded": "challenge not backed by the text, so ignored",
    "critic_unavailable": "critic unavailable, assessor's result kept",
    "revision_rejected": "revision rejected, assessor's result kept",
    "revision_unconfirmed": "revision not confirmed, assessor's result kept",
    "assessor_unavailable_classifier_severity": "assessor unavailable, classifier's severity kept",
}
FIELD = re.compile(r"(\w+)=(\S+)")
GRAPH_REASONS = {
    "ANALYSIS_OMITTED_MISSING_INFORMATION": "the analysis left out information the report does not give",
    "ANALYSIS_REQUIRED_FIELDS_EMPTY": "the analysis left required fields empty",
    "HIGH_SEVERITY_WITH_MISSING_INFORMATION": "high severity, with information missing (kept for the officer)",
    "CHECK_FLAGS_PRESENT": "spam, duplicate or privacy flags",
}


def _graph_step(fields: dict) -> str:
    def listed(value: str) -> str:
        return "none" if value in ("", "none") else value.replace(",", ", ")

    if fields.get("agent") == "incident_analysis":
        verb = "revised the analysis" if fields.get("kind") == "revise" else "analysed the report"
        follow = ", follow-up needed" if fields.get("needs_follow_up") == "True" else ""
        return (f"   - Incident Analysis {verb}: severity {fields.get('severity')}, type {fields.get('incident_type')},"
                f" missing details: {listed(fields.get('missing', ''))}{follow}")
    verdict = "PASSED" if fields.get("passed") == "True" else "did not pass"
    if fields.get("request_reanalysis") == "True":
        verdict = "DISAGREED and asked for a revision"
    reasons = [GRAPH_REASONS.get(code, code) for code in fields.get("reasons", "none").split(",") if code != "none"]
    again = " again" if fields.get("kind") == "recheck" else ""
    return (f"   - Integrity checked the analysis{again}: {verdict}, evidence {fields.get('evidence_quality')}"
            + (f" ({'; '.join(reasons)})" if reasons else ""))


def _graph_done(fields: dict) -> list[str]:
    revisions = fields.get("revisions", "0")
    out = [f"   - Graph finished: {revisions} revision(s) (the limit is 1), decision {fields.get('decision')},"
           f" evidence {fields.get('evidence_quality')}, result {fields.get('outcome')}"]
    if fields.get("urgent_revision_skipped") == "True":
        out.append("     Urgent report: sent to an officer without a revision, so it was not delayed.")
    if fields.get("escalate") == "True":
        out.append(f"     Officer case opened: priority {fields.get('priority')}, reason {fields.get('case_reason')}")
    out.append("     Integrity result recorded for the backup worker: "
               + ("yes" if fields.get("integrity_recorded") == "True" else "no (the backup worker checks it)"))
    return out


def report_steps_from_log(lines: list[str], report_id: str) -> list[str]:
    """The analysis stages for one report, in log order, from the backend's JSON log lines."""
    out: list[str] = []
    for raw in lines:
        record = _json(raw.strip())
        message = record.get("message", "") if record else raw.strip()
        if f"report_id={report_id}" not in message or not message.startswith(("incident_analysis_", "report_graph_")):
            continue
        event = message.split(" ", 1)[0]
        fields = dict(FIELD.findall(message))
        if event == "report_graph_step":
            out.append(_graph_step(fields))
        elif event == "report_graph_completed":
            out.extend(_graph_done(fields))
        elif event == "report_graph_fallback_to_job":
            out.append("   - The graph failed before any analysis finished; the plain analysis job ran instead")
        elif event == "incident_analysis_severity_stage":
            stage = STAGES.get(fields.get("stage", ""), fields.get("stage", "stage"))
            reason = REASONS.get(fields.get("reason_code", ""), fields.get("reason_code", ""))
            detail = []
            if "severity" in fields:
                detail.append(f"severity {fields['severity']}")
            if "confidence" in fields:
                detail.append(f"confidence {fields['confidence']}")
            out.append(f"   - {stage}: {reason}" + (f" ({', '.join(detail)})" if detail else ""))
        elif event == "incident_analysis_job_completed":
            out.append(f"   - Analysis finished ({float(fields.get('latency_ms', 0)) / 1000:.1f} s)")
        elif event == "incident_analysis_job_failed":
            out.append(f"   - Analysis did NOT finish: {fields.get('code')}, case priority {fields.get('priority')}")
        elif event == "incident_analysis_rerun_merge":
            out.append(f"   - Re-run with added details: severity {fields.get('severity')}")
        elif event == "incident_analysis_context":
            out.append("   - Re-run started with the reporter's added details" if fields.get("rerun") == "True"
                       else "   - Analysis started")
    return out


def _as_log_field(value) -> str:
    """A stored trace value in the log's spelling, so both print through the same helpers."""
    if value is None or value == []:
        return "none"
    if isinstance(value, list):
        return ",".join(str(item) for item in value)
    return str(value)


def report_steps_from_trace(trace: dict) -> list[str]:
    """The handoffs stored with the analysis (report_analyses.agent_trace, migration 023)."""
    out = [_graph_step({key: _as_log_field(value) for key, value in step.items()})
           for step in trace.get("steps") or []]
    done = {key: _as_log_field(value) for key, value in trace.items() if key != "steps"}
    out.extend(_graph_done({**done, "outcome": "saved"}))
    return out


def describe_report(report: dict, integrity: dict | None, analysis: dict | None, case: dict | None,
                    actions: list[dict], log_steps: list[str] | None,
                    stored_steps: list[str] | None = None) -> list[str]:
    lines = [f"Report {report['reference_code']}  (received {report['received_at']}, by {report['input_method']},"
             f" status {report['status']})", ""]
    lines.append("1. Integrity checked the report for spam, duplicates and patterns")
    if integrity:
        result = integrity.get("result") or {}
        lines.append(f"      State: {integrity['state']}"
                     + (f"; flags: {', '.join(integrity['flags'])}" if integrity.get("flags") else "; no flags")
                     + (f"; result: {result.get('status')}" if result.get("status") else ""))
        graph = integrity.get("graph_result")
        if graph:
            lines.append(f"      Checked inside the report graph: {'passed' if graph.get('passed') else 'did not pass'},"
                         f" evidence {graph.get('evidence_quality')}, reasons: {', '.join(graph.get('reasons') or []) or 'none'}")
        elif "graph_result" in integrity:
            lines.append("      Checked by the backup Integrity worker, not inside the report graph.")
    else:
        lines.append("      No integrity check stored.")
    lines.append("")
    lines.append("2. Report graph: Incident Analysis, Integrity's check of it, at most one revision, decision")
    if analysis:
        lines.append(f"      State: {analysis['state']}" + (f", model {analysis['model_id']}" if analysis.get("model_id") else ""))
        if analysis["state"] == "completed":
            lines.append(f"      Type {analysis.get('incident_type')}, severity {analysis.get('severity')},"
                         f" confidence {analysis.get('confidence')}")
            lines.append(f"      Warning signs: {', '.join(analysis.get('red_flags') or []) or 'none'};"
                         f" missing details: {', '.join(analysis.get('missing_details') or []) or 'none'}")
        for entry in analysis.get("severity_review_trace") or []:
            lines.append(f"      Note: {STAGES.get(entry.get('stage'), entry.get('stage'))}:"
                         f" {REASONS.get(entry.get('reason_code'), entry.get('reason_code'))}")
    else:
        lines.append("      No analysis stored yet.")
    if stored_steps:
        lines.append("      Handoffs, stored with the analysis:")
        lines.extend(stored_steps)
    if log_steps is None:
        lines.append("      (Add --log backend.log to see each severity stage"
                     + (" too.)" if stored_steps else ".)"))
    elif log_steps:
        lines.append("      Steps, from the backend log:")
        lines.extend(log_steps)
    else:
        lines.append("      No stages for this report in the log (was it saved while the report ran?).")
    lines.append("")
    lines.append("3. Decision rules")
    if case:
        lines.append(f"      Sent to an officer: priority {case['priority']}, reason {case['reason']},"
                     f" case state {case['state']}")
    elif analysis and analysis["state"] == "completed":
        lines.append("      Not sent to an officer (the rules did not escalate it).")
    else:
        lines.append("      No decision yet.")
    if actions:
        lines.append("")
        lines.append("4. Officer actions (human review)")
        for action in actions:
            lines.append(f"      {action['recorded_at']}: {action['decision']} -> {action['state_after']}")
    return lines


def report_from_db(db, ref: str | None, log_path: Path | None) -> list[str]:
    columns = "id,reference_code,country,region,status,received_at,input_method"
    query = db.table("reports").select(columns)
    if ref is None:
        query = query.order("received_at", desc=True)
    elif re.fullmatch(r"[0-9a-fA-F-]{36}", ref):
        query = query.eq("id", ref)
    else:
        query = query.eq("reference_code", ref.upper())
    rows = query.limit(1).execute().data
    if not rows:
        return ["No report found" + (f" for {ref}." if ref else ".")]
    report = rows[0]

    def one(table: str, select: str) -> dict | None:
        found = db.table(table).select(select).eq("report_id", report["id"]).limit(1).execute().data
        return found[0] if found else None

    try:  # graph_result needs migration 018; older databases fall back to the basic columns.
        integrity = one("report_integrity_checks", "state,flags,result,graph_result")
    except Exception:
        integrity = one("report_integrity_checks", "state,flags,result")
    columns = "state,incident_type,severity,confidence,red_flags,missing_details,model_id,severity_review_trace"
    try:  # agent_trace needs migration 023; older databases have only the log.
        analysis = one("report_analyses", columns + ",agent_trace")
    except Exception:
        analysis = one("report_analyses", columns)
    stored_steps = report_steps_from_trace(analysis["agent_trace"]) if analysis and analysis.get("agent_trace") else None
    case = one("report_cases", "id,priority,reason,state")
    actions = []
    if case:
        actions = (db.table("authority_actions").select("decision,state_after,recorded_at")
                   .eq("case_id", case["id"]).order("recorded_at").execute().data) or []
    log_steps = None
    if log_path:
        log_steps = report_steps_from_log(log_path.read_text(encoding="utf-8", errors="replace").splitlines(),
                                          report["id"])
    return describe_report(report, integrity, analysis, case, actions, log_steps, stored_steps)


# --- Command line -------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Show how the agents handed a case to each other.")
    parser.add_argument("kind", choices=("journey", "report"))
    parser.add_argument("id", nargs="?", help="journey case_id, or report reference code (SS-...) or id")
    parser.add_argument("--latest", action="store_true", help="the most recent journey or report")
    parser.add_argument("--file", type=Path, help="journey only: a saved trace file, no database needed")
    parser.add_argument("--log", type=Path, help="report only: the saved backend log, for each analysis stage")
    args = parser.parse_args(argv)

    if args.file:
        if args.kind != "journey":
            parser.error("--file works for journeys only")
        print("\n".join(journey_from_file(args.file)))
        return 0
    if not args.id and not args.latest:
        parser.error("give an id or --latest")
    if args.log and not args.log.exists():
        parser.error(f"no log file at {args.log}")

    from app.core.db import get_admin_client
    try:
        db = get_admin_client()
    except Exception:
        print("Cannot reach Supabase: set SUPABASE_URL and SUPABASE_SECRET_KEY in project/.env.", file=sys.stderr)
        return 1
    lines = (journey_from_db(db, None if args.latest else args.id) if args.kind == "journey"
             else report_from_db(db, None if args.latest else args.id, args.log))
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
