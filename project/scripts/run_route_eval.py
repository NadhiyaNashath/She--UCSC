"""Route-advice eval: the multi-agent route graph against a single structured call.

Scenarios come from scripts/build_route_scenarios.py (real router and scorer,
labels derived by rule). For each scenario that would call the route model:

  multi_agent   production: build_route_graph with the model-backed Route Risk
                agent (up to 3 tool calls) and Integrity's model audit, one
                revision, then the deterministic template. Approval mirrors
                app/modules/journeys/jobs.py: shown only when the audit passed
                and the advice was written by the model.
  single_agent  one call with the same system prompt and every route fact
                inline (the facts the tools would return), answer only. Then
                the same deterministic checks the audit applies; no model
                audit, no revision; the same template on failure.

Metrics per system: completion (model advice shown), pick in the allowed set,
pick at the minimum allowed exposure, deterministic grounding (audit_route_pick
on the advice), forbidden safety wording, provider errors (HTTP 429/other),
calls, tokens, seconds.

Each result also keeps the text, for side-by-side rating and for reading what
the audit rejected: ``advice`` (the system's last draft), ``shown_advice`` (what
the traveller would see: that draft if approved, otherwise the template) and,
for multi_agent, ``draft_advice`` (every draft in order).

Usage: python scripts/run_route_eval.py --systems multi_agent,single_agent --label route_v1 [--ids ...] [--pause 60]
Cost (estimated before the first run): about 3K tokens per model call;
multi_agent 3 to 7 calls per scenario, single_agent 1.

A per-minute rate limit comes from the test account, not from either system, so
the call waits as long as the provider asks and is sent again, for both systems.
``rate_limit_waits`` and ``waited_seconds`` record this, and ``seconds`` leaves
the waiting out. ``http_429`` counts only the limits that reached the system: a
daily limit, or a per-minute one still there after ``MAX_RATE_LIMIT_RETRIES``.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
os.environ.update(ROUTE_ADVICE_LLM_ENABLED="true", ROUTE_AUDIT_LLM_ENABLED="true")

import httpx  # noqa: E402

CALLS: list[dict] = []
WAITS: list[float] = []
MAX_RATE_LIMIT_RETRIES = 5
_post = httpx.Client.post


def _retry_after(response) -> float:
    try:
        return min(max(float(response.headers.get("retry-after")), 1.0), 90.0)
    except (TypeError, ValueError):
        return 30.0


def _recording_post(self, url, *args, **kwargs):
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        response, record = _timed_post(self, url, *args, **kwargs)
        if record["limit"] != "per_minute" or attempt == MAX_RATE_LIMIT_RETRIES:
            CALLS.append(record)
            return response
        wait = _retry_after(response) + 1.0
        WAITS.append(wait)
        time.sleep(wait)


def _timed_post(self, url, *args, **kwargs):
    started = time.monotonic()
    response = _post(self, url, *args, **kwargs)
    usage = {}
    try:
        usage = response.json().get("usage", {}) or {}
    except Exception:
        pass
    body = kwargs.get("json") or {}
    limit = None
    if response.status_code == 429:
        # Only which limit was hit; the provider message also names the organisation.
        message = str((response.json().get("error") or {}).get("message", "")).lower()
        limit = "per_day" if "per day" in message else "per_minute" if "per minute" in message else "other"
    return response, {"status": response.status_code, "tokens": int(usage.get("total_tokens", 0) or 0),
                      "limit": limit, "tools_offered": bool(body.get("tools")),
                      "seconds": round(time.monotonic() - started, 2)}


httpx.Client.post = _recording_post


def evaluate(scenario, advice, pick, by_model, approved, language):
    from app.modules.journeys.reasoning import _FORBIDDEN, audit_route_pick, prompt_row
    from app.shared.schemas.case_record import RouteToolOutput

    labels = scenario["labels"]
    rows = [prompt_row(RouteToolOutput.model_validate(r)) for r in scenario["route_tools"]]
    exposure = {r["route_id"]: r["exposure_count"] for r in scenario["route_tools"]}
    grounded, reason = audit_route_pick(advice, rows, pick, language) if advice else (False, "empty_advice")
    return {
        "advice": advice,
        "approved_model_advice": approved,
        "by_model": by_model,
        "pick": pick,
        "pick_in_allowed": pick in labels["allowed_route_ids"],
        "pick_min_exposure": pick is not None and exposure.get(pick) == labels["min_allowed_exposure"],
        "deterministic_audit": reason,
        "grounded": grounded,
        "forbidden_wording": bool(advice and _FORBIDDEN.search(advice)),
    }


def run_multi(scenario):
    from app.agents.integrity.agent import IntegrityAgent
    from app.agents.orchestrator.graphs import build_route_graph
    from app.agents.route_risk.agent import RouteRiskAgent
    from app.shared.schemas.case_record import CaseRecord, CorridorArea, RouteContext

    context = RouteContext.model_validate(scenario["route_context"])
    case = CaseRecord(id="00000000-0000-4000-8000-000000000001", country=context.country, region=context.region,
                      route_tools=scenario["route_tools"], route_context=context,
                      route_corridor=[CorridorArea.model_validate(a) for a in scenario["corridor"]])
    result = build_route_graph(RouteRiskAgent.from_settings(), IntegrityAgent.from_settings()).invoke(
        {"case": case})["case"]
    approved = bool(result.integrity and result.integrity.passed and result.route_risk
                    and result.final_route_advice == result.route_risk.advice and result.route_risk.by_model)
    verdicts = [json.loads(m.content) for m in result.trace if m.sender == "integrity"]
    drafts = [json.loads(m.content) for m in result.trace if m.sender == "route_risk"]
    advice = result.route_risk.advice if result.route_risk else None
    out = evaluate(scenario, advice, result.route_risk.recommended_route_id if result.route_risk else None,
                   bool(result.route_risk and result.route_risk.by_model), approved, context.language)
    out["audit_verdicts"] = [v.get("reason") for v in verdicts if v.get("verdict") != "assessed"]
    out["draft_failures"] = [d.get("model_failure") for d in drafts]
    out["drafts_by_model"] = [d.get("by_model") for d in drafts]
    out["draft_advice"] = [d.get("advice") for d in drafts]
    out["shown_advice"] = result.final_route_advice
    out["final_source"] = "route_risk_agent" if approved else "template"
    return out


def run_single(scenario):
    from app.agents.groq_client import GroqChatClient, RouteLLMError
    from app.agents.route_risk.agent import _exposure_statement, _quality, _reasons_only
    from app.agents.route_risk.prompts import LANGUAGE_NAMES, SYSTEM_PROMPT
    from app.core.config import get_settings
    from app.core.i18n import t
    from app.modules.journeys.agent_tools import ANSWER, model_functions
    from app.modules.journeys.config import get_journey_settings
    from app.modules.journeys.reasoning import audit_route_pick, comparisons, prompt_row, rules_pick, template_advice
    from app.shared.schemas.case_record import RouteContext, RouteToolOutput

    context = RouteContext.model_validate(scenario["route_context"])
    routes = [RouteToolOutput.model_validate(r) for r in scenario["route_tools"]]
    every = [prompt_row(r) for r in routes]
    allowed = [r.route_id for r in routes if r.allowed] or [rules_pick(every)]
    language = context.language
    payload = {"routes": every, "allowed_route_ids": allowed, "rules_choice": rules_pick(every),
               "comparisons": [comparisons(every, route_id, language) for route_id in allowed],
               "situation": {"mode": context.mode, "time_of_day": context.time_period,
                             "extra_time_choice": context.extra_time,
                             "start_or_destination_in_reported_area": context.unavoidable_areas > 0},
               "language": {"write_in": LANGUAGE_NAMES.get(language, "English"),
                            "this_route": t("route_this", language)}}
    quality = _quality(scenario.get("evidence_quality"))
    if quality:
        payload["evidence_quality"] = quality
    llm = GroqChatClient(get_settings().groq_api_key.get_secret_value(), get_journey_settings().route_advice_model,
                         SYSTEM_PROMPT)
    advice = pick = None
    failure = None
    try:
        reply = json.loads(llm.complete(json.dumps(payload, ensure_ascii=False), model_functions(False, True)))
        if reply.get("tool") == ANSWER:
            reply = reply["args"]
        text = _reasons_only(str(reply["advice"]).strip(), language)
        pick = reply.get("recommended_route_id")
        if text and isinstance(pick, str):
            advice = f"{text}\n{_exposure_statement(routes, pick, language)}"
        else:
            failure = "unusable"
    except RouteLLMError as error:
        failure = "rejected_reply" if error.rejected_reply else "unavailable"
    except Exception:
        failure = "unusable"
    passed = bool(advice) and audit_route_pick(advice, every, pick, language)[0]
    out = evaluate(scenario, advice, pick, advice is not None, passed, language)
    out["draft_failures"] = [failure]
    out["final_source"] = "single_agent" if passed else "template"
    out["shown_advice"] = advice if passed else template_advice([r.model_dump() for r in routes], language)
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenarios", type=Path, default=PROJECT / "tests" / "eval" / "route_scenarios.jsonl")
    parser.add_argument("--systems", default="multi_agent,single_agent")
    parser.add_argument("--label", required=True)
    parser.add_argument("--ids", default="")
    parser.add_argument("--pause", type=float, default=60.0, help="Seconds between scenarios (8K tokens/min tier).")
    args = parser.parse_args()
    scenarios = [json.loads(line) for line in args.scenarios.read_text(encoding="utf-8").splitlines() if line]
    scenarios = [s for s in scenarios if s["labels"]["model_invoked"]]
    if args.ids:
        scenarios = [s for s in scenarios if s["id"] in set(args.ids.split(","))]
    runners = {"multi_agent": run_multi, "single_agent": run_single}
    results = []
    for scenario in scenarios:
        for system in args.systems.split(","):
            CALLS.clear()
            WAITS.clear()
            started = time.monotonic()
            try:
                out = runners[system](scenario)
            except Exception as error:  # a crash is a failure to finish, recorded as such
                out = {"approved_model_advice": False, "crash": type(error).__name__}
            out.update(id=scenario["id"], system=system, seconds=round(time.monotonic() - started - sum(WAITS), 1),
                       rate_limit_waits=len(WAITS), waited_seconds=round(sum(WAITS), 1),
                       calls=len(CALLS), tokens=sum(c["tokens"] for c in CALLS),
                       http_429=sum(c["status"] == 429 for c in CALLS),
                       http_other_errors=sum(c["status"] >= 400 and c["status"] != 429 for c in CALLS),
                       call_log=list(CALLS))
            results.append(out)
            print(json.dumps({k: out.get(k) for k in ("id", "system", "approved_model_advice", "pick_in_allowed",
                                                      "grounded", "deterministic_audit", "audit_verdicts",
                                                      "draft_failures", "calls", "tokens", "http_429",
                                                      "rate_limit_waits")}),
                  flush=True)
            time.sleep(args.pause)
    summary = {}
    for system in args.systems.split(","):
        rows = [r for r in results if r["system"] == system]
        n = len(rows)
        summary[system] = {
            "scenarios": n,
            **{metric: sum(bool(r.get(metric)) for r in rows) for metric in (
                "approved_model_advice", "pick_in_allowed", "pick_min_exposure", "grounded", "forbidden_wording")},
            "http_429": sum(r["http_429"] for r in rows), "calls": sum(r["calls"] for r in rows),
            "tokens": sum(r["tokens"] for r in rows),
            "rate_limit_waits": sum(r["rate_limit_waits"] for r in rows),
        }
    out_dir = PROJECT / "docs" / "evidence" / "diagnosis" / args.label
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "route_eval.json").write_text(json.dumps({"summary": summary, "results": results}, indent=2,
                                                        ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
