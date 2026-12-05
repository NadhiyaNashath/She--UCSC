# Route advice eval: route_v2 (4 December 2026)

Multi-agent route graph against a single structured call, on the 28 scenarios in `tests/eval/route_scenarios.jsonl` that call a model (19 English, 5 Sinhala, 4 Tamil). Model: `openai/gpt-oss-20b` on Groq. One run per scenario and system. Runner: `scripts/run_route_eval.py`. Full results, including every draft, are in [route_eval.json](route_eval.json).

## Results

| | Single agent | Multi-agent |
|---|---|---|
| Model advice approved and shown | 23 of 28 | 22 of 28 |
| English | 18 of 19 | 18 of 19 |
| Sinhala | 4 of 5 | 2 of 5 |
| Tamil | 1 of 4 | 2 of 4 |
| Picked an allowed route | 28 of 28 | 28 of 28 |
| Final draft passed the rule audit | 23 of 28 | 26 of 28 |
| Model calls | 28 | 96 |
| Tokens | 89,724 | 202,846 (2.3 times) |
| Median seconds per scenario, rate-limit waits left out | 1.2 | 3.8 |

**The multi-agent system did not get more advice approved, and it cost more.** The approval counts are not a like-for-like measure of quality: multi-agent advice has to pass a model audit as well as the rules, and single-agent advice does not. Which advice is better needs human rating; the advice from this run has not been rated. A separate blind comparison on 15 other frozen scenarios was rated by two people: see [benchmark_summary.md](../../benchmark_summary.md). The per-language groups are too small to compare.

## What the model audit caught (diagnosis item 12)

The model audit reads only drafts that have already passed the rule audit, so each of its rejections is something the rules let through. It rejected drafts in 11 scenarios (14 drafts, counting rejected revisions). Decision: **keep the model audit.** It stays opt-in (`ROUTE_AUDIT_LLM_ENABLED`).

The case to quote, `route_25_bambalapitiya_rajagiriya_drive_any_en_night`:

- Draft: "You'll spend only 0.9 km inside reported areas, less than route-3's 0.4 km."
- Rule audit: passed.
- Model audit: rejected.
- Revision: the false comparison was removed, and the advice was approved.

The six English scenarios with a rejection were checked by hand against the route facts. Each first draft held a claim that was wrong or overstated:

| Scenario | Claim in the first draft | Route facts | After revision |
|---|---|---|---|
| 02 | "avoid 0.5 km inside reported areas" | 0.5 km is what the route still passes through | approved |
| 07 | "much less than the 2.2 km of other quick routes" | the other routes have 2.6, 1.7 and 0.4 km | approved |
| 10 | "unlike other routes that go through 2 areas" | one other route passes none (the weakest case) | approved |
| 15 | the other route has "only 0.2 km more inside reports" | it has 0.2 km less | approved |
| 22 | "keeps you in the least distance inside reported areas" (0.7 km) | another route has 0.1 km | rejected again, template shown |
| 25 | "0.9 km ... less than route-3's 0.4 km" | 0.9 is more than 0.4 | approved |

**The audit also misses things.** The approved revision for scenario 15 still says the other route "is 8 min longer but only adds 0.2 km in reported areas", when it has less distance in reported areas.

The rejections in the five Sinhala and Tamil scenarios (14, 16, 21, 24, 29) have not been checked by a fluent reader.

## How the run was made

- Run in three parts (`route_v2_part1` to `part3`) on free-tier keys with a limit of 8,000 tokens a minute.
- In part 1, six multi-agent runs hit that limit, which cut off their revision or audit. They were run again (`route_v2_part1b`) after the runner was changed to wait and resend on a per-minute limit. The combined file uses the reruns for those six and marks each row with `source_run`. The original results are kept in `route_v2_part1`.
- Parts 1b, 2 and 3 had no rate-limit failures. The change affects only how rate limits are handled, not prompts, models or checks.

## Limitations

- One run per scenario, so differences of one or two results mean nothing.
- The trips are fictional and use synthetic reports.
- The hand check of English rejections was not independent and did not cover approved drafts of either system, which can also hold wrong claims.
