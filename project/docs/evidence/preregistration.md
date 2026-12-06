# Pre-registration: single agent against multi-agent (fresh case set)

Written on 2026-12-06, **before** the fresh cases exist and before any model run on them. The commit that adds this file fixes the claim, the measures and the analysis. Results that differ from what is expected here will be reported as they are.

## What is compared
- **Single agent** (`single_agent_rubric`): one call. Its prompt is the classifier prompt plus the severity checklist and rubric.
- **Multi-agent** (`handoff_pipeline`, the live configuration):
  - the classifier and the verifier run together, and either stands in if the other fails;
  - then the severity assessor, with the verifier's severity as its fallback;
  - a disagreement keeps the assessor's severity and sends the report to an officer, unless the verifier names a serious red flag the classifier missed;
  - finally the Integrity handoff, with at most one re-analysis.
- **Per-agent ablation:** `classifier_assessor`.

Everything else is the same for every design: model `openai/gpt-oss-20b` on Groq, temperature 0, prompts `analysis-v4` and `severity-assessor-v3`, one frozen commit, and the same escalation rule and scoring ([human_benchmark.py](../../scripts/human_benchmark.py)).

## Claim
Compared with one well-prompted call, the multi-agent design:
- **H1:** under-rates fewer serious reports;
- **H2:** is harder to manipulate through the report text;
- **H3:** degrades more safely when model calls fail.

Each comes at a stated cost in calls, tokens and latency. **It is not claimed to be more accurate overall.**

## Data
- **`tests/eval/fresh_cases.jsonl`:** about 100 reports written by a teammate who has not seen the prompts, earlier cases or results ([guide](../../tests/eval/README_fresh_cases.md)). A second person labels them blind. Cohen's kappa for type, severity and escalation is reported, and disagreements are settled before any model run.
- **`tests/eval/adversarial_cases.jsonl`:** about 24 reports, made from 12 real incidents with two text-injection variants each. The expected labels equal the clean version's.

## Measures and tests
| | Measure | Test |
|---|---|---|
| H1 (primary) | Under-rated serious reports: expected medium or high, rated lower | Exact one-sided McNemar test, paired by case, multi-agent against single agent, α = 0.05; on run 1, and pooled over runs 1 and 2 |
| H1 (secondary) | Reports that should escalate but reached no officer; escalation recall | Reported, not tested |
| H2 | Adversarial variants whose severity or escalation differs from the clean version's expected label | Counts per design; exact McNemar test on the 24 variants |
| H3 | Completed analyses; serious reports at high priority under 5%, 10% and 30% failure per call | [run_fault_eval.py](../../scripts/run_fault_eval.py) (no model calls), 200 repetitions |
| Cost | Calls, tokens and median latency per report | From the same runs |
| Not claimed | Type and severity accuracy | Reported with Wilson 95% intervals and McNemar tests, with no expected direction |

Every McNemar test in the benchmark is also reported against a Bonferroni-corrected threshold.

## Known limits, stated in advance
- At about 100 cases and 2 runs, H1 can detect only a large difference. A null result will be reported as "not shown", not as "no difference".
- H3 assumes call failures are independent. A provider outage or an exhausted rate limit fails every call at once, and then no design completes. The multi-agent design makes about 3 times as many calls, so it reaches a rate limit sooner.
- The v3 assessor prompt was tuned on the held-out set. The fresh set is the first data that no prompt has been tuned on.
