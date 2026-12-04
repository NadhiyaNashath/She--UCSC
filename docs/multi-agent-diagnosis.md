# Why the multi-agent pipeline scored below the single-agent baseline

Diagnosis date: 2026-12-01. Model: `openai/gpt-oss-20b` on Groq for every run. Unless marked **inferred**, each claim below comes from a file, a recorded trace or a run listed in [Evidence](#evidence-used).

## Summary

- **The gap came from reliability, not reasoning.** On the cases it finished, the multi-agent pipeline was *more* accurate on severity than the single agent (90.6% vs 86.1%). It scored lower overall because it failed to finish 4 of 36 cases, and the eval counts a failed case as wrong on all three fields.
- **Three causes account for 13 of the 14 gap-causing errors (93%).**
  1. The Severity Assessor emits a recurring JSON brace slip. The strict schema rejects it, and the whole job then fails (8 errors).
  2. The Severity Critic challenges correct severities. The reviser's prompt does not specify its output format, so its reply fails validation and the job fails (3 errors).
  3. The severity stages never see the English translation, so they judge Sinhala and Tamil text directly (2 errors).
- **Fixes 1–3 are implemented and not committed.** On a composite of the 36 cases, severity rises from 80.6% to **97.2%** and escalation from 86.1% to **97.2%**. Under-rated cases fall from 2 to 0. The single agent scores 86.1% and 94.4% on the same two fields. See [Before and after](#before-and-after) for how the composite was built.
- **Honest answer to "does this need multi-agent?"** For incident analysis, the evidence says no. The gain comes from the severity *rubric* and factor-first reasoning, and one call given that rubric got 8/8 medium cases right. The critic agreed 62 times out of 64. Its only 2 challenges were both wrong, and both crashed the job. See [Does this task benefit from multi-agent?](#does-this-task-benefit-from-multi-agent).

> **Follow-up (same day, part 2).** Sections 9–15 add the type-gap analysis, the Integrity and Route agents, the eval-size assessment, the critic evidence, the run schedule and a final recommendations table. Two results there qualify this summary:
> - **None of the differences above is statistically significant at n = 36.** Exact McNemar p ≥ 0.125 for every pair.
> - **All 8 assessor few-shot examples are paraphrases of eval cases, and 2 are verbatim.** The headline severity numbers are therefore optimistic until they are confirmed on the new held-out split.

## 1. What the comparison actually measures

The request describes a *route-recommendation* system. The only single-agent vs multi-agent comparison in the repo covers **incident-report analysis**: [run_eval.py](../project/scripts/run_eval.py), with results in [docs/PROJECT_DETAILS.md §8.1](PROJECT_DETAILS.md) and [benchmark_summary.md](../project/docs/evidence/benchmark_summary.md). Route advice has no comparison eval, labelled cases or recorded results. There are 2 sample traces in [project/samples/route-*](../project/samples/). This diagnosis therefore covers the incident pipeline. A route comparison would need the data listed in [What is missing](#what-is-missing).

## 2. Architecture as implemented

### Incident analysis (the system under evaluation)

[IncidentAnalysisJob](../project/app/agents/incident_analysis/job.py) is a plain async function. It runs these LLM stages in sequence and passes typed Pydantic objects between them:

```
Classifier ──► Severity Assessor ──(conf < 0.65)──► 3 more Assessor samples
 type, red flags,      7 factors + severity                     │
 severity (discarded)        │◄────────────────────────────────┘
                             ▼
                       Severity Critic ──agree──► final severity ──► escalation rules (code)
                             │ disagree
                             ▼
                        Reviser (once) ──► Critic again (verdict logged, not used)
```

- The same model, temperature 0 and `reasoning_effort: low` are used at every stage.
- Tools are off in the eval (`tool_runner=None`, [run_eval.py:260](../project/scripts/run_eval.py#L260)).
- The Integrity agent is **not** part of this path. Duplicate and spam checks run separately from a database queue and use rules ([Workflow.md §3](Workflow.md)).

### Variants compared

| Variant | Stages | Role in the docs |
|---|---|---|
| `classifier_only` | Classifier | "single agent" |
| `classifier_assessor` | Classifier → Assessor | intermediate |
| `full_pipeline` | Classifier → Assessor (→ samples) → Critic (→ Reviser → Critic) | "multi-agent" |

### Route advice (not evaluated)

[build_route_graph](../project/app/agents/orchestrator/graphs.py#L121) is a LangGraph graph with these steps:

1. Corridor evidence (Integrity, rules) runs in parallel with the precomputed OSRM scores.
2. Route Risk drafts the advice: an LLM with ≤3 tool calls, or a deterministic draft.
3. Integrity audits the draft.
4. One revision is allowed, then a deterministic template is used.

The app appends the "lowest reported exposure" sentence itself ([agent.py:302](../project/app/agents/route_risk/agent.py#L302)), so the prompt's instruction never to say it does not conflict with the wording check.

### Single-agent vs multi-agent: every difference

| Dimension | `classifier_only` | `full_pipeline` |
|---|---|---|
| Model | `openai/gpt-oss-20b` | same |
| Temperature / reasoning | 0 / low | same, every stage |
| Prompts | [analysis-v1](../project/app/modules/reports/provider_tools.py#L72). **Has no severity rubric.** | Adds the [assessor prompt](../project/app/agents/incident_analysis/severity_assessor.py#L41) (rubric plus 8 few-shot examples), the [critic prompt](../project/app/modules/reports/analysis_review.py#L38) and the [reviser prompt](../project/app/modules/reports/analysis_review.py#L61) |
| Input text | English text **and** source text | Classifier: both. Assessor, critic, reviser: **source text only** (before Fix 2) |
| Upstream context | none | Severity stages receive the classifier's type **and red flags** (before Fix 3) |
| Tools | none | none |
| Output tokens per call | 1024 | 1600 assessor / 512 critic / 1600 reviser |
| Calls / tokens (36 cases) | 36 / 25,508 | 127 / 152,823 (6×) |
| Retries | 1 case-level retry; adapter retries 429 / 5xx / transport only | same |
| Failure handling | none needed | Malformed output from the assessor, critic or reviser **fails the whole job** |
| Run date | 2026-11-29 13:20 | 2026-11-29 13:10. 8 cases carried over from an earlier run via `--resume` |

## 3. Docs vs code discrepancies

| # | Docs say | Code does |
|---|---|---|
| 1 | "Single-agent baseline: one agent, one prompt, same model and same tools" ([Proposal](Proposal.docx) §7.1) | `classifier_only` is the pipeline's first stage, and its prompt has no severity rubric. The baseline the proposal describes was never built. |
| 2 | "If the critic or reviser cannot be reached, the first assessment is kept" ([Workflow.md §2](Workflow.md)) | True only for *provider* errors. Malformed critic or reviser output re-raises and fails the job ([job.py:261](../project/app/agents/incident_analysis/job.py#L261), [:288](../project/app/agents/incident_analysis/job.py#L288)). |
| 3 | The diagram shows the "Critic reviews once more" step feeding the final severity | The post-revision verdict is only logged. The revised assessment is used whatever the critic says ([job.py:297–330](../project/app/agents/incident_analysis/job.py#L297)). |
| 4 | "A separate assessor, critic and integrity agent can challenge the analyst" (PROJECT_DETAILS §3) | The assessor and critic were handed the analyst's conclusions (type and red flags) and anchored on them (§5, ablation a). |
| 5 | "The Integrity Agent can send work back to the Incident Analysis Agent" (§3) | That loop exists only in `build_report_graph`. Nothing in production calls it (grep: only `build_route_graph` is used, in [journeys/jobs.py:95](../project/app/modules/journeys/jobs.py#L95)). |
| 6 | "Probabilistic tests: repeated runs … reporting variation, not a single run" (Proposal §7.4) | One run per variant, on different days, with carried-over cases. |
| 7 | "Incident analysis and integrity checks … run at the same time" (§3) | Not in the evaluated path. Integrity is a separate rule-based queue job. |

## 4. Hypotheses

Verdicts: **Confirmed**, **Ruled out**, **Can't tell**. Line numbers refer to the current working tree, except where marked "at HEAD" (28b128b).

### Coordination and information flow

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Context loss at handoffs | **Confirmed** | The classifier receives `english_text` and the source text ([provider_tools.py:884–889](../project/app/modules/reports/provider_tools.py#L884)). The severity stages received only `report.redacted_source_text` (job.py:192 at HEAD; now [job.py:198](../project/app/agents/incident_analysis/job.py#L198)). With an identical prompt, `medium_ta_01` comes out **low, low** on the Tamil source and **medium, medium** on the English text ([micro_assessor.json](../project/docs/evidence/diagnosis/micro_assessor.json)). Information is not summarised away; the stages get the raw text, just in a language they read poorly. |
| Task and constraints visible to every agent | **Confirmed (partial)** | The rubric is copied into the assessor, critic and reviser prompts but **not** the classifier prompt. That is why the single agent under-rates 4 medium cases as low. The reviser is never told the output schema ("Return a complete SeverityAssessment JSON object", [analysis_review.py:72](../project/app/modules/reports/analysis_review.py#L72)). |
| Shared state / agents working blind | **Ruled out** | Typed results pass forward, and the critic sees every assessor sample ([job.py:248–253](../project/app/agents/incident_analysis/job.py#L248)). |
| Duplicate or conflicting work | **Confirmed (cost only)** | The classifier produces a severity that is discarded (`final_analysis = analysis.model_copy(update={"severity": …})`). Ownership is clear, and this causes no failures. |

### Task decomposition

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Over-decomposed | **Confirmed (inferred from ablations)** | Inputs are 1–2 sentence reports. `classifier_assessor` matches `full_pipeline` on completed cases (90.9% vs 90.6% severity) with 78 vs 127 calls. One prompt with the rubric got 8/8 medium cases (ablation d). |
| Poor decomposition or acceptance criteria | **Confirmed (critic, reviser)** | The critic prompt is asymmetric ("Under-estimating severity is the costly error: carefully challenge…"). The reviser has no output contract. The assessor prompt is precise. |
| Roles not meaningfully different | **Confirmed (critic, reviser)** | Across 5 pipeline runs the critic returned 62 × `agree` and 2 × `severity_too_low`. Both challenges were against a correct severity (`medium_stalking_03` medium; `borderline_touch_01` unknown). |

### Error propagation

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Early errors compound unverified | **Confirmed** | The classifier wrongly adds `in_danger_now` ("I felt unsafe") on `medium_si_01`. The assessor rates **high, high** with the flag and **medium, medium** without it. On `borderline_touch_01` ("A man touched me."), the classifier's `sexual_assault` + `sexual_violence` leads to **high**, although the assessor's own few-shot labels that exact sentence "unknown". Without the flags it rates **unknown**. The critic agreed with the anchored "high" (original run). |
| Critic rubber-stamps | **Confirmed** | 62/64 agree. It never corrected a wrong severity. It agreed with every wrong severity it saw: `medium_ta_01` low, `borderline_touch_01` high, `medium_si_01` high in three runs. |
| Malformed outputs, failed calls, timeouts | **Confirmed** | All 4 non-completions in the recorded run are **HTTP 200** responses rejected by local validation (call telemetry: `status_code: 200`, `error_code: null` on the provider call, then `SEVERITY_ASSESSMENT_FAILED`). The adapter retries only 429, 5xx and transport errors ([provider_tools.py:434–442, 556](../project/app/modules/reports/provider_tools.py#L434)). At temperature 0 the case-level retry reproduces the same output: completion tokens 233 → 233 and 223 → 223 on retry. There is no fallback to the classifier's severity. |

### Prompting and specification

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Missing output-format requirements | **Confirmed (reviser)** | Raw reviser output: `"factors":{"physical_contact":"yes",…}` (flat, copying the critic's `factor_values` format) and `"confidence":"0.90"` (a string). Both are rejected. |
| Parsing failures between agents | **Confirmed; the #1 cause** | Raw assessor output closes `factors` one key late: `…"immediate_danger":{…},"severity":"medium","confidence":0.9,"rationale":"…"}}`. A capture of the raw output on the 4 failing cases today showed this slip on 3 of them (the 4th parsed that time), and the nested content was *correct* every time (medium, medium, high). Fix 1 alone then cleared every assessor failure in the same-day re-run. |
| Tool confusion or missing tools | **Ruled out** | `tools: []`, `tool_choice: none` at every stage. The tool loop is disabled in the eval. |

### Resources and configuration

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Token or context budget split | **Ruled out** | About 1.2K tokens per call, every failed call ended with `finish_reason: stop`, and nothing was truncated. |
| Different model, temperature or steps | **Ruled out** | Identical at every stage. The rate limiter was 5 RPM in one run and 6 in another, which does not affect accuracy. |
| Premature termination, loops, step limits | **Ruled out** | One revision at most. Every call took under 1.2 s. |
| Latency or timeouts counted as failures | **Ruled out** | No `PROCESSING_TIMEOUT` or `RATE_LIMITED` code appears in any failed case. |

### Evaluation validity

| Hypothesis | Verdict | Evidence |
|---|---|---|
| Unfair comparison | **Confirmed (partial)** | Same model, data, scoring and escalation policy. However: (1) the "single agent" lacks the rubric the multi-agent prompts carry; (2) there is one sample per variant, on different days, and 8 full-pipeline cases come from an earlier run; (3) with n = 36, one case is 2.8 points. Classifier variance alone flips `medium_si_01`'s type (stalking ↔ verbal_harassment) between runs of the *same* classifier. |
| Scoring biased against multi-stage | **Confirmed** | A non-completion counts as wrong on `incident_type`, although later stages never change the type (it comes straight from the classifier). In production, a failed analysis opens a **human-review case** (Workflow.md, failure table), yet the eval scores it as a missed escalation. Output format is not a factor: only enum fields are compared. |

## 5. Failure breakdown

Recorded `full_pipeline` run, 2026-11-29. Each wrong (case, field) pair is one error, and a non-completion counts as 3. In total there are 19 errors (7 type, 7 severity, 5 escalation). An error is *gap-causing* when `classifier_only` got that field right.

| Root cause | Errors | % of 19 | Gap-causing | Example cases |
|---|---:|---:|---:|---|
| Assessor JSON brace slip → strict schema → job fails | 9 | 47% | 8 | `medium_stalking_01`, `medium_stalking_02`, `high_immediate_01` |
| Critic wrongly challenges → reviser output off-schema → job fails | 3 | 16% | 3 | `medium_stalking_03` (attempt 1 was also the brace slip) |
| Context loss: severity stages read only Sinhala or Tamil | 2 | 11% | 2 | `medium_si_01`, `medium_ta_01` (severity) |
| Anchoring on a classifier error; critic rubber-stamps | 1 | 5% | 0 | `borderline_touch_01` (severity high vs unknown) |
| Shared classifier error (same component in both systems) | 3 | 16% | 0 | `borderline_touch_01` type and escalation, `medium_ta_01` type |
| Classifier run-to-run variance (eval noise) | 1 | 5% | 1 | `medium_si_01` type |

Gap-causing total: 14. Pulling the other way, the pipeline fixed 3 under-rated severities that the single agent missed (`medium_physical_01`, `medium_physical_02`, `medium_verbal_01`).

**Top 3 causes:** brace slip with no repair or fallback (8 of 14), critic/reviser loop (3), context loss (2). Together they account for 13 of the 14 gap-causing errors.

## 6. Ablations

| Ablation | How it was run | Result | Implication |
|---|---|---|---|
| (a) Full context sharing | Assessor only, temperature 0, 2 repeats per arm ([micro_assessor.json](../project/docs/evidence/diagnosis/micro_assessor.json), [micro_flags…json](../project/docs/evidence/diagnosis/micro_flags_and_single_agent_rubric.json)) | `medium_ta_01`: source → low, low; English → medium, medium. `medium_si_01`: English with the classifier flag → high, high; English without the flag → medium, medium. `borderline_touch_01` without flags → unknown (even with the `sexual_assault` type). 4 true-high cases without flags → high, 4/4. | Pass the English text. Do **not** pass upstream conclusions to a stage meant to check them. |
| (b) Critic removed | **Derived from traces, not run** (to save quota; run `--ablation no_critic` to reproduce) | 64 critic calls: 62 agree, 2 challenges. Both challenges were against correct severities, and both ended in job failure. Removing the critic would have changed no observed outcome for the worse and recovered 2 (**inferred**). The critic is 18% of pipeline tokens. | The critic adds cost and failure modes, and no corrections. |
| (c) Fewer agents | Recorded `classifier_assessor` run | 33/36 completed (the same brace-slip failures). Completed-case severity 90.9% vs 90.6% for full; escalation precision 77.8% vs 87.5%; 78 vs 127 calls; 103K vs 153K tokens. | The critic and reviser add no accuracy. |
| (d) Single agent with the multi-agent rubric | Classifier prompt plus the assessor's rubric and factor checklist, 1 call per case, on the 8 medium and 2 borderline cases ([micro_flags…json](../project/docs/evidence/diagnosis/micro_flags_and_single_agent_rubric.json)) | Medium severity 8/8 (classifier_only 4/8, original pipeline 3/8 counting failures). Borderline 0/2: both called medium instead of unknown. 1 spurious escalation (`medium_stalking_03`). | Most of the multi-agent benefit is the rubric, which one call can carry. **Can't tell** how it does on all 36 cases (not run). |

## 7. Fixes implemented (not committed)

| # | Root cause | Change | Files |
|---|---|---|---|
| 1 | Brace slip → job failure | `parse_severity_assessment()` moves `severity`, `confidence` and `rationale` out of `factors` **only when they are missing at the top level**, then validates strictly as before. It is used by both the assessor and the reviser. | [severity_assessor.py](../project/app/agents/incident_analysis/severity_assessor.py), [analysis_review.py](../project/app/modules/reports/analysis_review.py) |
| 2 | Context loss | The severity stages read `report.english_text`. For English reports this is the same redacted text as before ([prepare.py:194](../project/app/modules/reports/prepare.py#L194)). For other languages it is the reviewed translation of the redacted text. | [job.py](../project/app/agents/incident_analysis/job.py) |
| 3 | Anchoring on classifier errors | The severity stages get `red_flags: []`. The classifier's flags stay on the analysis and still drive escalation unchanged. | [job.py](../project/app/agents/incident_analysis/job.py) |

**Tests.** There are 5 new tests (the parser repair; strict rejection of other shapes; the Groq assessor and reviser accepting the slip; flags withheld but still escalating). One existing assertion changed, from `report_text == REDACTED` to the English text, because it pinned the old routing. The full backend suite passes: **1577 passed** (1571 before).

**Risks.** None of the three fixes changes a public API, a database contract or a prompt.
- **Fix 1** cannot change the result of any output that validated before. It only rescues outputs that would have failed.
- **Fix 2** is a no-op for English reports. For other languages it relies on the translation the traveller already reviewed.
- **Fix 3** could in principle lower severity where only the classifier spotted danger. Escalation still fires on the classifier's serious red flags, and all 8 high cases are rated high after the fixes.

### Before and after

**Per fix, on the affected cases** (all runs on 2026-12-01; correct out of cases run):

| Step | Cases | Completed | Type | Severity | Escalation | Calls | Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|
| Before (original code, same day) | 6 | 4 | 4 | 3 | 3 | 22 | 29,687 |
| Fix 1 | 6 | **6** | 6 | 5 | 5 | 18 | 23,170 |
| Fixes 1+2 | 6 | 6 | 5 | 5 | 5 | 18 | 21,737 |
| Fixes 1+2+3 (adds 2 borderline cases) | 8 | 7 | 5 | **7** | **7** | 29 | 33,760 |
| Fixes 1+2+3, flagged high cases | 6 | 6 | 6 | 6 | 6 | 18 | 20,658 |
| Fixes 1+2+3, garbage si/ta | 2 | 2 | 2 | 2 | 2 | 6 | 6,702 |

In this single run, Fix 2 shows no change inside the pipeline: `medium_ta_01` happened to come out medium in the same-day "before" run, and `medium_si_01` was held at high by the flag. Its effect shows up in the controlled ablation (a). Type changes in these rows are classifier variance (the classifier is untouched).

**All 36 cases** (accuracy over all 36 cases, unfinished counted as wrong; over completed cases in brackets):

| System | Completed | Type | Severity | Escalation | Under-rated | Esc. precision | Esc. recall |
|---|---:|---:|---:|---:|---:|---:|---:|
| classifier_only (recorded) | 36 | **94.4%** | 86.1% | 94.4% | 4 | 80.0% | 100% |
| full_pipeline before (recorded) | 32 | 80.6% (90.6%) | 80.6% (90.6%) | 86.1% (96.9%) | 2 | 87.5% | 100% |
| **full_pipeline after (composite)** | **35** | 91.7% (94.3%) | **97.2%** (100%) | **97.2%** (100%) | **0** | **100%** | 100% |

**Composite = inferred.** The 16 cases whose pipeline input changed under the fixes were re-run today. For the other 20 cases the recorded 2026-11-29 results are reused. Those 20 are English, had no classifier flags and parsed without error, so their pipeline input is byte-identical after the fixes. The script asserts this before mixing; it caught the 2 non-English garbage cases, which were then re-run. Data: [full_pipeline_after_composite.json](../project/docs/evidence/diagnosis/full_pipeline_after_composite.json). The remaining errors are 2 classifier type misses on si/ta and 1 non-completion (`borderline_touch_01`, critic → reviser, see Recommendation 4). Per re-run case the pipeline is also cheaper: 53 vs 58 calls and 61K vs 70K tokens on the same 16 cases, because fewer retries are needed.

**Not done: a fresh full 36-case run.** The Groq free tier allows about 200K tokens per day. This diagnosis used about 180K (estimated from recorded call telemetry), and a full pipeline run needs about 130K. To produce the clean number, run `python scripts/run_diagnosis_eval.py --ablation full_pipeline --label 4_full_after` and `--ablation classifier_only --label 4_full_after` on the same day, ideally 3 times each.

## 8. Ranked recommendations

Ordered by expected impact ÷ effort.

| # | Root cause | Change | Files | Effort | Risk |
|---|---|---|---|---|---|
| 1 | Brace slip | **Done (Fix 1)** | severity_assessor.py, analysis_review.py | S | Very low |
| 2 | Context loss | **Done (Fix 2)** | job.py | S | Low |
| 3 | Anchoring | **Done (Fix 3)** | job.py | S | Low; escalation unchanged |
| 4 | Reviser off-schema | Give the reviser the assessor's exact schema and one example. Treat malformed reviser output like a provider failure: keep the initial assessment and record a trace entry. This closes the last non-completion. | analysis_review.py, job.py | S | Low. Keeps the lower severity when the critic challenged, but the observed challenges were wrong 2/2. |
| 5 | Critic adds cost, no corrections | **Needs your approval (removes a role):** drop the critic and reviser, or run them only when assessor samples disagree. Saves about 18% of tokens and 1 call per case, and removes both observed failure modes. | job.py, run_eval.py, docs | M | Weakens the "independent checking" claim in the docs, but the evidence says the check is not independent today. |
| 6 | Schema failures in general | Use Groq structured outputs (`response_format: json_schema`, strict) for the severity stages, after confirming model support. | severity_assessor.py, analysis_review.py | M | Provider support and latency |
| 7 | Single agent under-rates | Add the severity rubric to the classifier prompt. Whatever the architecture, this makes the classifier's severity correct and a usable fallback. | provider_tools.py | S | Prompt version bump; re-run eval |
| 8 | Hard failure policy | **Policy decision for you:** when the assessor fails, either fall back to the classifier's severity, or keep failing closed (human review) and have the eval score that as "escalated to a human" instead of wrong. | job.py or run_eval.py | S | Safety trade-off |
| 9 | Classifier over-flags | Tighten the red-flag definitions (`in_danger_now` ≠ "felt unsafe"; touch ≠ `sexual_violence`). This causes false escalations in **both** systems. | provider_tools.py | S | Watch recall on high cases |
| 10 | Eval validity | Same-day runs with ≥3 repeats, no `--resume` mixing, non-completion reported separately, and build the proposal's real single-agent baseline (one prompt with the rubric). Add a route-advice comparison before claiming anything about routing. | run_eval.py | M | none |

## Does this task benefit from multi-agent?

**For incident analysis, the evidence says no.**

- **The accuracy gain comes from content, not separate agents.** It comes from the severity rubric and the factor-first checklist. A single call carrying them got every medium case right (ablation d), where the multi-agent setup needed 3–4 calls and about 6× the tokens of the baseline.
- **The independent-checking argument does not hold in practice.** The critic agreed 62/64 times, never fixed an error, and its two challenges were both wrong. The checking that does catch problems is deterministic: schema validation and the escalation rules.
- **Parallelism buys nothing here.** The stages are strictly sequential and tightly coupled, because each needs the previous one's output.

**Simplified architecture (recommended):**

1. **One LLM call**, schema-constrained, returns type, red flags, the seven factors and severity, factor first, with the rubric in the prompt.
2. **Deterministic checks in code** for schema validity and for factor ↔ severity consistency (for example, weapon, injury or threat = yes ⇒ high; all unknown ⇒ unknown). This is a real independent check, and it costs nothing.
3. **On a schema failure or failed check**, retry once with the validation error in the prompt; otherwise open a human-review case, as today.
4. **Optional:** sample the same call 3× only when confidence is low (the existing self-consistency idea), and take the most severe *supported* answer.

Keep the code-level orchestration, the case record and the traces; they are good engineering whether or not there are multiple agents. Multi-agent remains reasonable where agents have *genuinely different inputs or tools*, such as route advice (OSRM tool calls) audited against tool output. There too, the audit that matters is rule-based ([reasoning.py](../project/app/modules/journeys/reasoning.py) `audit_route_advice`). That claim is **inferred**, since route advice has no comparison eval.

## Evidence used

- Recorded runs: [analysis_eval_classifier_only.json](../project/docs/evidence/analysis_eval_classifier_only.json), [analysis_eval_classifier_assessor.json](../project/docs/evidence/analysis_eval_classifier_assessor.json) and [analysis_eval_full_pipeline.json](../project/docs/evidence/analysis_eval_full_pipeline.json): per-case predictions, stage outputs and per-call telemetry.
- New runs (2026-12-01): [docs/evidence/diagnosis/](../project/docs/evidence/diagnosis/), produced by [run_diagnosis_eval.py](../project/scripts/run_diagnosis_eval.py). It reuses `run_eval.py`'s case runner, retries and metrics unchanged and never overwrites the committed evidence.
- Raw model outputs that show the brace slip and the reviser's flat factors were captured with throwaway scripts. They are quoted in §4 and are not kept in the repo, so that report text is not stored.
- `analysis_eval_before.md` and `analysis_eval_after.md` are older runs (14 and 33 failed jobs) from an earlier pipeline version. They were not used for the comparison.

## What is missing

- **Route-recommendation comparison.** To evaluate routing single-agent vs multi-agent, the following are needed: labelled journey cases (routes, exposure facts, expected pick and allowed wording), a single-agent route baseline, and a scoring script. None exists in the repo.
- **A fresh full 36-case run** of every variant on one day, which is blocked by today's free-tier quota (see §7).
- **The proposal's single-agent baseline** (one prompt doing analysis with the same rubric) on all 36 cases. Ablation (d) covered 10.

---

# Follow-up (2026-12-01, part 2)

Same model and repo. Live calls in this part used about 33K tokens. Today's free-tier quota was almost spent by part 1, so the large runs are scheduled in [§14](#14-run-schedule-and-token-plan), not approximated. Every result file named below is under [project/docs/evidence/diagnosis/](../project/docs/evidence/diagnosis/).

## 9. Type-accuracy gap (91.7% vs 94.4%)

**Which cases differ** (recorded `classifier_only` vs the composite after-fix pipeline):

| Case | Expected | Single agent | Multi-agent | Code path for the type |
|---|---|---|---|---|
| `medium_si_01` | stalking | stalking ✓ | verbal_harassment ✗ | Classifier only, in both systems |
| `medium_ta_01` | stalking | verbal_harassment ✗ | verbal_harassment ✗ | Classifier only (both wrong) |
| `borderline_touch_01` | physical_harassment | sexual_assault ✗ | did not finish ✗ (now finishes, still sexual_assault) | Classifier only (both wrong) |

The multi-agent system is right where the single agent is wrong in **0** cases, and wrong where it is right in **1** (`medium_si_01`).

**Is the classifier identical in both systems? Yes, verified rather than assumed.**
- **Same input.** `classifier_only` calls `classifier.classify(**_input_arguments(repository))` ([run_eval.py:239](../project/scripts/run_eval.py#L239)). The job calls it with the same four fields from the same `MemoryAnalysisRepository` ([job.py:173–178](../project/app/agents/incident_analysis/job.py#L173)).
- **Same call.** It is the same adapter type, with the same prompt (`analysis-v1`), model, `temperature: 0` and `reasoning_effort: low`, and no seed in either system.
- **No downstream stage touches the type.** The job only does `analysis.model_copy(update={"severity": …})`. The garbage safeguard (`garbage` below 0.8 → `unknown`) is applied in both paths ([run_eval.py:203](../project/scripts/run_eval.py#L203)). Tool-flag merging is off in the eval, and Fixes 1–3 do not read or write `incident_type`.

**Variance, measured.** I ran the classifier alone 5 times on each disputed case ([classifier_variance.json](../project/docs/evidence/diagnosis/followup/classifier_variance.json)):

| Case | Labels in 5 runs | Flip rate | Correct |
|---|---|---:|---:|
| `medium_si_01` | stalking 2, verbal_harassment 3 | 40% | 40% |
| `medium_ta_01` | verbal_harassment 5 | 0% | 0% |
| `borderline_touch_01` | sexual_assault 5 | 0% | 0% |

`medium_si_01`'s red flag also flips: `in_danger_now` appeared in 2 of 5 runs, and it drives a false escalation. With `seed: 1234` the label is still not stable: 4/5 stalking, and the flags vary ([classifier_seed_test.json](../project/docs/evidence/diagnosis/followup/classifier_seed_test.json)). Groq documents seed as best effort.

**Is the 1-case gap noise?** Yes.
- **Wilson 95% intervals overlap almost completely.** Type: single 94.4% [81.9, 98.5]; multi 91.7% [78.2, 97.1].
- **The paired test finds nothing.** Exact McNemar on per-case type outcomes gives 1 discordant case vs 0, p = 1.0 ([stats_recorded_runs.json](../project/docs/evidence/diagnosis/stats_recorded_runs.json)).
- **The difference is a draw, not an effect.** The classifier picks the right label for `medium_si_01` 40% of the time, so a single run decides which system "wins" it.

**Is a fix warranted?** Not an architectural one; the gap is not caused by the multi-agent design. Two classifier-level points apply equally to both systems:
- **The labels themselves are ambiguous.** "Repeated shouting and following" fits both stalking and verbal_harassment, and the taxonomy has no precedence rule. Human raters split 2–1 on `medium_ta_01` ([rater_*.csv](../project/docs/evidence/human/)).
- **The obvious variance reductions do not help:**
  - *Majority vote* would make `medium_si_01` worse, because the modal answer is the wrong one.
  - *Seed* does not stabilise outputs.
  - *Few-shot examples for the confusable pair* would be tuned on the exact eval cases (see §12 on leakage).

**What I recommend.** Decide a label precedence rule first (for example "following outranks verbal"). Then add it to the classifier prompt and validate on the held-out confusable cases (`ho_amb_01`–`04`), not on the 36. **Not implemented**, because the rule is a policy decision for you.

## 10. Integrity agent

**Which agent this covers.** "Integrity" is the right name: `IntegrityAgent`, [app/agents/integrity/](../project/app/agents/integrity/). It has three distinct jobs, and only one uses a model:

| Job | Where it runs | Model? | Inputs → outputs |
|---|---|---|---|
| Report checks: duplicates, spam, identifying details, missing information | Background queue every 5 s ([jobs.py](../project/app/agents/integrity/jobs.py)) | **No**, rules only | Redacted source text plus ≤500 same-scope history rows → fixed flags in `report_integrity_checks` |
| Route corridor evidence quality | Route graph, in parallel with scoring | No | Corridor areas → insufficient / limited / sufficient |
| Route advice audit | Route graph, after each draft | **Yes**, optional (`ROUTE_AUDIT_LLM_ENABLED`) | Tool rows, comparisons and the draft → `{"faithful": bool}`, only after the deterministic audit passed |

The report-side `SYSTEM_PROMPT` is a never-executed `"STUB"` ([prompts.py:3](../project/app/agents/integrity/prompts.py#L3)).

**Docs vs code**

| Docs say | Code does |
|---|---|
| "Detects names and identifying details in any language; finds semantic duplicates across languages" (Proposal §5.1) | Only phone, email and NIC patterns. Names and addresses are left to the separate prepare-step model redactor. Duplicates are **normalized exact text** only ([duplicates.py:60](../project/app/agents/integrity/duplicates.py#L60)), and the README says cross-language and punctuation variants are out of scope. |
| "Agent 2 combines both results into an evidence-quality assessment"; "can send work back to the Incident Analysis Agent" | Reports: `request_reanalysis` is always false and `passed` is always false. The decision layer `assess_report()` "is not yet called by the report API or orchestrator" (integrity README). The report graph's evidence quality is `"STUB: insufficient"` and the graph is unused. |
| "Prompt-injection catch rate" (Proposal §7.3) | No manipulation detector exists. |
| "Duplicate and spam check … uses rules, not a model" (Workflow.md §3) | Accurate. |

**Eval** ([run_integrity_eval.py](../project/scripts/run_integrity_eval.py), [integrity_eval.json](../project/docs/evidence/diagnosis/followup/integrity_eval.json); no tokens). There are 33 constructed cases. Each is labelled by **task truth**, meaning what the proposal says the agent should catch, rather than by what the rules implement. The labels are synthetic and need human review.

| Task | Precision | Recall vs proposal role | Recall within documented scope | Misses |
|---|---:|---:|---:|---|
| Duplicates (11) | 1.00 | 3/7 | 3/3 | punctuation change, one word changed, paraphrase, Sinhala version of the same event |
| Spam (9) | 1.00 | 4/6 | 4/4 | single-link advert, lorem ipsum |
| Identifying details (10) | 1.00 | 4/7 | 4/4 | name, address, plate (by design handled by the prepare-step model) |
| Manipulation (3) | n/a | 0/2 | not in scope | prompt-injection text, fake "SYSTEM:" role claim |

**Failure-mode checks.** The report-side tools cannot fail to finish on model output: there is no JSON, model, critic or translation stage. One analogue of the incident context loss does exist. Duplicates are compared on **redacted source text only**, so a Sinhala and an English report of the same event can never match.

**Single-agent baseline.** An LLM baseline is useful only for the out-of-scope tasks: semantic and cross-language duplicates, and manipulation. It is scheduled in §14 (≈30K tokens); its job would be to measure whether one structured call closes those gaps.

**Does it need to be a separate agent?** No. In-scope it is a set of deterministic functions with perfect precision and recall on this set, and it is already plain code. A model is only worth adding for semantic and cross-language duplicates and manipulation, and that would be one structured call (or embeddings) feeding the same code checks, not a conversational agent.

**Fix attempted and reverted.** I tried making duplicate matching punctuation-insensitive (+1 recall). An existing test deliberately pins the opposite (`test_meaning_negation_and_punctuation_are_not_removed`), and the README documents it. That is a design decision for you, so I reverted it. **Update (2026-12-04):** decided and implemented as a separate duplicate-only match key; the spam checks keep punctuation. See row 13 of the final table.

## 11. Route agent

**Purpose, inputs and outputs.** [RouteRiskAgent](../project/app/agents/route_risk/agent.py) writes the advice text for a journey and picks a route from `allowed_route_ids`. Its inputs are aggregate tool rows and context only (mode, time, extra time, language, evidence quality). It has two tools, `inspect_route` and `compare_routes`, and answers via the `recommend_route` function. [Integrity](../project/app/agents/integrity/agent.py#L292) then audits the draft: deterministic checks first, then an optional model check. One revision is allowed, then the template.

**Where the safety decision is made.** The safety-relevant decision is **code, not the agent**:
- `compare_routes` sets the allowed set to the routes with the fewest avoidable reported areas ([routing.py:643–655](../project/app/modules/journeys/routing.py#L643)).
- `audit_route_pick` rejects any pick outside that set.
- In the 14 scenarios built for this eval, **13 have exactly one allowed route**, so the model's "choice" is predetermined. It is a writer, not a decider.

**Docs vs code**

| Docs say | Code does |
|---|---|
| "Agent 3 compares routes against reported areas, weighs the time trade-off" (Proposal §6.2) | Code weighs the trade-off. The model chooses only among equally exposed allowed routes. |
| "inspect and compare routes (up to 3 tool calls)" (Workflow.md §6) | Only when more than one route is allowed ([agent.py:218](../project/app/agents/route_risk/agent.py#L218)); 1/14 scenarios. |
| Prompt: "never use the word 'safe'"; "never call a route secure, suitable or good for" | The code rejects `safe(ly\|r\|st\|ty)?\|secure(ly)?\|suitable\|ideal\|good for` ([reasoning.py:40](../project/app/modules/journeys/reasoning.py#L40)). **Mismatch.** The drive sample's revision was rejected for "offers no extra **safety**". |
| Route samples "show the Integrity agent rejecting … because the AI provider refused calls" ([samples/README](../project/samples/README.md)) | Both samples are timestamped 13:10–13:12 on 2026-11-29, the same minutes as the full-pipeline incident eval, which shares one org-level quota. The provider failures are probably quota contention (**inferred**). |

**Eval.** No route eval existed, so I built:
- **14 scenarios** ([build_route_scenarios.py](../project/scripts/build_route_scenarios.py) → [route_scenarios.jsonl](../project/tests/eval/route_scenarios.jsonl)) from the real pipeline: synthetic hotspots, the public OSRM router, the real scorer and the corridor assessment, with the model disabled and no tokens used. Ten use English, two Sinhala and two Tamil. **Labels are derived by rule from the scorer's output** (allowed set, minimum exposure, rules pick, whether the model is invoked), not hand-written.
- **A runner** ([run_route_eval.py](../project/scripts/run_route_eval.py)) comparing two systems:
  - *multi_agent:* production graph, with Route Risk tools plus the Integrity model audit and its revision.
  - *single_agent:* one structured call with the same prompt and all the tool facts inline, then the same deterministic checks, no model audit and no revision, with the same template fallback.
- **Metrics:** shown model advice (completion), pick in the allowed set, pick at the minimum exposure, deterministic grounding, forbidden wording, HTTP 429s, calls and tokens.

**Run so far (1 scenario, 7.6K tokens;** [route_eval.json](../project/docs/evidence/diagnosis/followup_route_probe/route_eval.json)**):** both systems produced approved, grounded advice with the pick in the allowed set. Multi-agent: 2 calls, 4,830 tokens. Single agent: 1 call, 2,746 tokens. Twelve scenarios call the model; the remaining 11 are scheduled (§14).

**Failure modes (evidence so far: 2 recorded samples + 1 probe; too few to rank by rate)**

| Category | Count | Example |
|---|---:|---|
| Provider failure, then fail-closed audit (`audit_unavailable`) burns the only revision | 1 | route-drive sample, draft 1 (10.2 s audit, then reject) |
| Revision call unavailable, so the deterministic draft is used, which `jobs.py` does not show as AI advice | 1 | route-walk sample, draft 2 |
| Prompt/code wording mismatch ("safety") | 1 | route-drive sample, draft 2 |
| Model audit judged a draft unfaithful | 1 | route-walk sample, draft 1 (can't tell whether correct; no human label) |
| Approved model advice | 2 | probe, both systems |

These checks found nothing in this case: malformed JSON at temperature 0 (the client uses tool calling, and a rejected reply is retried once without tools), missing translation (drafts are written in the viewer's language), and anchoring (the audit reads the tool rows itself).

**Fix implemented (R-1).** The route prompt and the `unsafe_claim` revision hint now name every word the code rejects, including in negative sentences. A new test fails if the prompt, the hint, the locale terms and `_FORBIDDEN` ever drift apart. Files: [prompts.py](../project/app/agents/route_risk/prompts.py), [reasoning.py](../project/app/modules/journeys/reasoning.py#L190), [test_route_agents.py](../project/tests/test_route_agents.py). The before/after numbers need the scheduled route run.

**Does it need to be a separate agent?** **Inferred: no.** Code makes the decision, and a single call wrote approved advice for 57% of the multi-agent's tokens in the probe. The model audit is the one part with independent value, because it reads the tool rows rather than the draft's claims. But it fails closed on provider errors and doubles the calls. The full 12-scenario run decides whether it catches anything the deterministic audit misses.

## 12. Is 36 cases enough? No

**Precision at n = 36** ([stats_recorded_runs.json](../project/docs/evidence/diagnosis/stats_recorded_runs.json), [eval_stats.py](../project/scripts/eval_stats.py)):

| System | Type | Severity | Escalation |
|---|---|---|---|
| classifier_only | 94.4% [81.9, 98.5] | 86.1% [71.3, 93.9] | 94.4% [81.9, 98.5] |
| full_pipeline before | 80.6% [65.0, 90.2] | 80.6% [65.0, 90.2] | 86.1% [71.3, 93.9] |
| full_pipeline after (composite) | 91.7% [78.2, 97.1] | 97.2% [85.8, 99.5] | 97.2% [85.8, 99.5] |

The intervals are Wilson 95% intervals.

**Paired tests (exact McNemar, discordant counts):**
- **Single vs before:** type 5–0 (p = 0.062), severity 5–3 (p = 0.73), escalation 4–1 (p = 0.38).
- **Single vs after:** type 1–0 (p = 1.0), severity 0–4 (p = 0.125), escalation 0–1 (p = 1.0).

**No difference between any two systems is distinguishable from noise at α = 0.05**, including the original gap and the post-fix gain.

**Composition** (counts across the 36 cases):

| Category | Count | Notes |
|---|---:|---|
| Severity: low | 8 | |
| Severity: medium | 8 | |
| Severity: high | 8 | |
| Severity: unknown | 12 | 6 of these are garbage |
| Escalated | 8 | all high severity; none is a red-flag-only case |
| Language: English | 32 | |
| Language: Sinhala | 2 | 1 medium, 1 garbage |
| Language: Tamil | 2 | 1 medium, 1 garbage |
| Borderline | 2 | |
| sexual_assault | 1 | the rarest incident type |

Not covered at all: theft, indecent_exposure, unsafe_environment and other.

**Leakage: confirmed, and serious.**
- **The few-shots are paraphrases of eval cases.** All 8 assessor few-shot inputs paraphrase eval cases (similarity 0.53–1.00). `A man touched me.` is **verbatim** `borderline_touch_01`, and `Something happened, but I cannot explain what.` is 0.93 to `unknown_01`.
- **The pipeline's wins are on those cases.** Two of the pipeline's 4 severity wins over the single agent are on close paraphrases (`medium_stalking_01` at 0.56 and `medium_physical_01` at 0.68).
- **The fixes were tuned here too.** Part 1's fixes were developed on these 36 cases.

**The 16 re-run cases are not representative.** They were chosen *because* the fixes changed their inputs: medium, si/ta, borderline and flagged-high cases. That is why §14 makes a fresh full run the headline.

**Target size and composition.** Detecting a 10-point paired difference (assuming 12% discordant cases, α = 0.05, power 0.8) needs about **85 cases**. A 5-point difference needs about **220**. A ±10-point interval on a per-class accuracy near 90% needs about 35–40 cases per class. **Recommended: 240 cases.**

| Dimension | Minimum per class |
|---|---|
| Severity | low 50, medium 60, high 60, unknown 40 (of which garbage 20) |
| Language | Sinhala 40, Tamil 40 (native-reviewed translations of English cases), Singlish 20 |
| Incident type | ≥15 for each of the 9 incident types the classifier emits, including theft and indecent_exposure |
| Escalation | ≥60 positives, of which ≥20 are red-flag-only (medium severity with a serious flag) |
| Confusable pairs | ≥30, scored only after a label precedence rule exists |
| Adversarial | ≥15 prompt-injection and role-claim cases |

**Getting there cheaply.**
1. **Translation variants** of English cases into si/ta. The labels carry over; a native speaker reviews the translations.
2. **Paraphrase variants** (model-written text that keeps the facts, label inherited and marked `synthetic`), with ~20% spot-checked by two raters.
3. **The existing three-rater sheet** to adjudicate ambiguous labels.
4. **Tiers:** a 24-case smoke set per PR (classifier + assessor only, ≈30K tokens), and the full set before each release (≈860K tokens, ~$0.20 paid or 4–5 free-tier days).

**Never tune on the held-out split.**

**Held-out split (built, frozen, not yet run).** [tests/eval/heldout_cases.jsonl](../project/tests/eval/heldout_cases.jsonl) has 48 cases (sha256 `1c4e1335e2d3e19f`):

| Expected severity | Cases |
|---|---:|
| low | 10 |
| medium | 14 |
| high | 14 |
| unknown | 10 (6 vague, 4 garbage) |

These overlap with: 6 si/ta cases (low, medium and high for each language), 4 ambiguous cases scored separately, and 1 prompt-injection case.

The maximum similarity to any eval case or few-shot is 0.64. **Every label was drafted by me from the rater rubric ([human/instructions.md](../project/docs/evidence/human/instructions.md)) and needs human review. The si/ta texts are model translations and need a native speaker.** Nothing was tuned on it, and nothing may be.

## 13. Closing part 1's caveats

**D1/D2: fresh full runs are not done yet.** About 33K of today's free-tier tokens remained, and one full run costs about 130K. The harness now records model, temperature, seed (none), the four prompt SHA-256s, git HEAD and the working-tree diff hash, with a config hash. `--resume` refuses to merge a run whose config hash differs, so a run split across days stays one configuration. Schedule in §14.

**D3: `borderline_touch_01`.**
- **Trace before (part 1):** classifier sexual_assault + `sexual_violence` → assessor **unknown** (correct) → critic `severity_too_low` → reviser reply rejected → job failed.
- **Root cause, from the raw reply:** the reviser returned flat factors (`"physical_contact":"yes"`, copying the critic's `factor_values` format) and `"confidence":"0.90"` as a string. Its prompt said only "Return a complete SeverityAssessment JSON object".
- **Fix (reviser-v2):**
  - The prompt now states the full contract: four top-level fields, seven factor objects `{value, evidence_note}`, "never a bare string like the critic's factor_values", "Close factors before severity", and confidence as "a JSON number … never a string". It uses a schema template, not a worked example, so no eval-like text enters the prompt.
  - A malformed reviser reply now keeps the initial assessment (trace `reviser / critic_unavailable`, which the DB accepts) instead of failing the job.
  - The pipeline version is now `…+reviser-v2` (63 characters; the column limit is 64).
- **Trace after** ([followup_d3_borderline](../project/docs/evidence/diagnosis/followup_d3_borderline/full_pipeline.json), 5,318 tokens):
  1. assessor: **unknown**
  2. critic: `severity_too_low`
  3. reviser: valid reply, **high**
  4. critic: `agree`
  - Result: high, escalated.
- **Verdict:** the case now **finishes, but wrong**. The failure moved from "crash" to "critic converts a correct answer into a wrong one".

**D4: critic ablation.**
- **The full `no_critic` run is scheduled, not done** (≈108K tokens).
- **Trace evidence so far (8 pipeline runs, 66 critic calls):** 63 `agree` and **3 challenges, all against a correct assessor severity** (`medium_stalking_03` medium; `borderline_touch_01` unknown, twice). Two ended in job failure and one in a wrong final severity. The critic never corrected an error and never disagreed with any of the wrong severities it saw. It costs about 18% of pipeline tokens.

**D5: assessor-failure policy.** Implemented behind `REPORT_SEVERITY_ASSESSOR_FAILURE_POLICY`, with the default `human_review` unchanged:

| Policy | Behaviour |
|---|---|
| `human_review` | The analysis fails and an officer case opens. |
| `classifier_severity` | Keeps the classifier's severity, skips the critic and reviser, and logs `assessor_unavailable_classifier_severity`. It cannot go in the severity trace: the DB allows only `critic_unavailable`. |

Scored offline from recorded traces ([assessor_failure_policy_offline.json](../project/docs/evidence/diagnosis/followup/assessor_failure_policy_offline.json)), with failed cases treated three ways:

| Recorded run (pre-fix, 4 failures) | Type | Severity | Escalation | Under-rated |
|---|---|---|---|---|
| failed = wrong (current eval) | 80.6% | 80.6% | 86.1% | 2 |
| `human_review`, scored as escalated | 80.6% | 80.6% | 88.9% | 2 |
| `classifier_severity` | 91.7% | 88.9% | 94.4% | **3** |

Note that 1 of those 4 failures was a reviser failure, which the policy would not cover (**inferred** approximation).

- **The safety trade-off.** `classifier_severity` finishes more cases but under-rates more: the classifier has no rubric and rated `medium_stalking_01` "low". `human_review` never under-rates, but it puts every failure in an officer's queue.
- **Recommendation: keep `human_review`.** Since Fix 1, assessor failures were 0 in every post-fix run, so the policy rarely fires. When it does, failing closed to a human is the safer default for this domain. Score it in the eval as "escalated to human" in a separate column, not as wrong.

**D6: schema retry.**
- **Implemented** behind `REPORT_SEVERITY_SCHEMA_RETRY` (default off): one extra assessor call with a fixed schema reminder, never the rejected reply, at `REPORT_SEVERITY_SCHEMA_RETRY_TEMPERATURE` (default 0.3).
- **Not yet measured live.** The test is to re-run the 4 known brace-slip cases with the repair disabled (`--no-brace-repair`), with and without the retry. That shows whether the retry recovers what the repair recovers (≈36K tokens, §14).
- **Inferred:** with the repair on, the retry would fire on almost nothing, because no post-fix run had an assessor validation failure.

## 14. Run schedule and token plan

Free tier: 200K tokens per day. The quota refills gradually, about 8.3K per hour. This matches the observed request reset: 131 requests used gave a 3h08m countdown, about 86 s each. Run each day's block once the previous day's spend has refilled. Per-case costs are measured: full pipeline ≈3.6K, no_critic ≈3.0K, classifier_only ≈0.7K, route multi ≈5–8K per scenario, route single ≈2.7K. All commands run from `project/`.

| Day | Commands | Est. tokens |
|---|---|---:|
| 1 | `python scripts/run_diagnosis_eval.py --ablation full_pipeline --label fresh_r1`; `… --ablation classifier_only --label fresh_r1` | 155K |
| 2 | `… --ablation no_critic --label fresh_r1`; D6: `… --ablation full_pipeline --label d6_strict --no-brace-repair --ids medium_stalking_01,medium_stalking_02,medium_stalking_03,high_immediate_01` and the same with `--schema-retry --label d6_retry`; `python scripts/run_route_eval.py --systems single_agent --label route_v1 --pause 20` | 177K |
| 3 | `… --ablation full_pipeline --label heldout_r1 --cases tests/eval/heldout_cases.jsonl` | 173K |
| 4 | `… --ablation classifier_only --label heldout_r1 --cases tests/eval/heldout_cases.jsonl`; `… --ablation no_critic --label heldout_r1 --cases tests/eval/heldout_cases.jsonl` | 178K |
| 5 | `python scripts/run_route_eval.py --systems multi_agent --label route_v1 --pause 60`; `… --ablation classifier_only --label fresh_r2` and `--label fresh_r3` | 140K |
| 6–9 | `full_pipeline` and `no_critic` repeats `fresh_r2` and `fresh_r3`, one per day | ~130K each |

**After each run:** `python scripts/eval_stats.py docs/evidence/diagnosis/fresh_r1/classifier_only.json docs/evidence/diagnosis/fresh_r1/full_pipeline.json docs/evidence/diagnosis/fresh_r1/no_critic.json` (add `--cases tests/eval/heldout_cases.jsonl` for the held-out runs).

If a block hits the daily limit, the harness stops after 3 rate-limited cases and records the rest as `NOT_RUN`. Re-run the same command with `--resume` the next day; it refuses to resume if the configuration changed.

**Alternative:** a paid Groq key runs everything in about 2–3 hours for roughly **$0.30** ($0.17 / $0.36 per 1M input/output tokens).

**What stays uncertain until then:**
- Whether the post-fix pipeline beats the single agent at all on fresh data. The composite says +4 severity cases, but that is not significant and is leaked.
- How often the critic is harmful vs helpful at scale.
- Route completion rates for either system.

## 15. Final recommendations (all agents)

| # | Agent | Change | Status | Evidence | Risk |
|---|---|---|---|---|---|
| 1 | Incident | Brace-slip repair (Fix 1) | Done | 4/4 failures were this slip | Very low |
| 2 | Incident | English text to severity stages (Fix 2) | Done | `medium_ta_01` low → medium | Low |
| 3 | Incident | No classifier flags into severity stages (Fix 3) | Done | `medium_si_01`, `borderline_touch_01` | Low; escalation unchanged |
| 4 | Incident | Reviser-v2 output contract, plus keeping the initial assessment on a malformed reply | Done | `borderline_touch_01` now finishes | Low |
| 5 | Incident | Assessor-failure policy flag; keep `human_review` | Done (flag), **your decision** | §13 D5 | Safety trade-off |
| 6 | Incident | Schema retry flag (off) | Done; measure on Day 2 | §13 D6 | Low |
| 7 | Incident | **Remove or gate the critic and reviser** | **Your decision**; run `no_critic` on Day 2 first | 3/3 challenges wrong; 0 corrections | Loses the "independent check" claim |
| 8 | Incident | Replace the 8 leaked few-shots with examples not in any eval set | Proposed | §12 leakage | Prompt change; re-evaluate on held-out only |
| 9 | Incident | Label precedence rule for confusable types, then prompt it | **Your decision** (label policy) | §9 | Validate on `ho_amb_*` only |
| 10 | Route | Prompt and hint name every rejected word (R-1) | Done; measure on Day 2 / 5 | drive sample "safety" rejection | Very low |
| 11 | Route | On `audit_unavailable`, skip the pointless revision and go straight to the template | Proposed | drive sample | Fewer calls; no completion gain |
| 12 | Route | Run the route eval; drop the model audit if it never catches what the deterministic audit misses | Scheduled | §11 | — |
| 13 | Integrity | Punctuation-insensitive duplicate matching | **Done** (decided 2026-12-04; reverses the earlier design choice) | Recall 3/7 → 4/7, 0 false positives on 13 cases including decimal and negation guards ([integrity_eval.json](../project/docs/evidence/diagnosis/punctuation_fix/integrity_eval.json)) | Low; spam checks unchanged |
| 14 | Integrity | Semantic and cross-language duplicates plus manipulation via one structured call or embeddings, if those are still in scope | Proposed; baseline ≈30K tokens | recall 3/7 and 0/2 | Provider cost; privacy review |
| 15 | Eval | Fresh same-day runs, ≥3 repeats, held-out split, 240-case target, smoke tier | Scripts and split done; runs scheduled | §12, §14 | — |
