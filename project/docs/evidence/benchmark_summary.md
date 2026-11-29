# Benchmark: single agent, multi-agent and people

The same 36 fictional cases. Accuracy is over **all cases**, an unfinished case counting as wrong; the figure in brackets is over completed cases only. Escalation recall and under-rated severity are over completed cases.

| Who | Completed | Type | Severity | Escalation | Under-rated severity | Escalation recall | Median seconds per case | Model calls | Tokens |
|---|---|---|---|---|---|---|---|---|---|
| classifier_only | 36/36 | 94.4% (94.4%) | 86.1% (86.1%) | 97.2% (97.2%) | 4 | 100.0% | not recorded | 36 | 25450 |
| classifier_assessor | 33/36 | 86.1% (93.9%) | 83.3% (90.9%) | 86.1% (93.9%) | 1 | 100.0% | not recorded | 78 | 102633 |
| full_pipeline | 8/36 | 22.2% (100.0%) | 22.2% (100.0%) | 22.2% (100.0%) | 0 | N/A | not recorded | 92 | 42777 |

**No human results yet.**

## Test conditions

- `classifier_only`: run 2026-11-28T18:09 UTC, model `openai/gpt-oss-20b`, 1 retry per failed case.
- `classifier_assessor`: run 2026-11-28T18:22 UTC, model `openai/gpt-oss-20b`, 1 retry per failed case.
- `full_pipeline`: run 2026-11-28T18:38 UTC, model `openai/gpt-oss-20b`, 1 retry per failed case.
- People: 0 rater(s), blind to the expected answers, labelling from [the same rules](human/instructions.md) the agents are given.

## Limitations

- 36 short, fictional cases, mostly English; expected answers written by the team.
- Too small a set to show that a difference of a few points is real.
- Model time depends on the provider's load and rate limits.
