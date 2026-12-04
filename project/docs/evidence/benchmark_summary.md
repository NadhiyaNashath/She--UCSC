# Benchmark: single agent, multi-agent and people

## Read this first

- **Case set:** 36 cases (8 low, 8 medium, 8 high, 12 unknown; 32 en, 2 si, 2 ta; 8 should escalate). Short, fictional, written by the team; expected answers are the team's labels and have not been independently reviewed.
- **Every model row is a single run** with `openai/gpt-oss-20b` (Groq, temperature 0); `full_pipeline` also carries over cases from an earlier run. No row has been repeated, so run-to-run variation is not measured.
- **The multi-agent rows describe old code.** All model runs predate the fixes made from 2026-12-01 to 2026-12-04 (see [the diagnosis](../../../docs/multi-agent-diagnosis.md)). Fresh same-day runs with 3 repeats are scheduled but not done.
- **No difference in this file is statistically significant.** Every paired comparison with the single agent (exact McNemar test, two-sided, alpha = 0.05) has p >= 0.05. Do not read any row as better or worse than another from these numbers.
- **These cases leaked into the assessor prompt.** All 8 of its few-shot examples paraphrase cases here (one verbatim), so the `classifier_assessor` and `full_pipeline` rows are optimistic. The held-out set (48 cases) has no model runs in this file yet.

## Results

Accuracy counts an unfinished case as wrong, over all cases. CI is the Wilson 95% interval. Escalation recall is caught / should escalate, over finished cases. Under-rated counts finished cases rated below their expected low/medium/high severity.

| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | Escalation recall |
|---|---|---|---|---|---|---|---|
| classifier_only | `openai/gpt-oss-20b`, 2026-11-29, 1 run, 36 cases | 36/36 | 94.4% (34/36; CI 82%-98%) | 86.1% (31/36; CI 71%-94%) | 94.4% (34/36; CI 82%-98%) | 4 of 24 | 8/8 |
| classifier_assessor | `openai/gpt-oss-20b`, 2026-11-28, 1 run, 36 cases | 33/36 | 86.1% (31/36; CI 71%-94%) | 83.3% (30/36; CI 68%-92%) | 86.1% (31/36; CI 71%-94%) | 1 of 24 | 7/7 |
| full_pipeline | `openai/gpt-oss-20b`, 2026-11-29, 1 run + 8 cases carried over from an earlier run, 36 cases | 32/36 | 80.6% (29/36; CI 65%-90%) | 80.6% (29/36; CI 65%-90%) | 86.1% (31/36; CI 71%-94%) | 2 of 24 | 7/7 |
| rater_1 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 91.7% (33/36; CI 78%-97%) | 88.9% (32/36; CI 75%-96%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 7/8 |
| rater_2 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 94.4% (34/36; CI 82%-98%) | 91.7% (33/36; CI 78%-97%) | 97.2% (35/36; CI 86%-100%) | 2 of 24 | 8/8 |
| rater_3 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 88.9% (32/36; CI 75%-96%) | 86.1% (31/36; CI 71%-94%) | 91.7% (33/36; CI 78%-97%) | 2 of 24 | 7/8 |

## Is any difference real? Paired tests against `classifier_only`

Same 36 cases, each row against the single agent's run of 2026-11-29. Cells read *cases only this row got right - cases only `classifier_only` got right*, then the exact McNemar p-value.

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| classifier_assessor | 0-3, p = 0.25, not significant | 3-4, p = 1.00, not significant | 0-3, p = 0.25, not significant |
| full_pipeline | 0-5, p = 0.06, not significant | 3-5, p = 0.73, not significant | 1-4, p = 0.38, not significant |
| rater_1 | 1-2, p = 1.00, not significant | 5-4, p = 1.00, not significant | 2-2, p = 1.00, not significant |
| rater_2 | 2-2, p = 1.00, not significant | 4-2, p = 0.69, not significant | 2-1, p = 1.00, not significant |
| rater_3 | 1-3, p = 0.62, not significant | 5-5, p = 1.00, not significant | 2-3, p = 1.00, not significant |

With 36 cases, one case is 2.8 points and the 95% intervals above span about 20-30 points, so differences of a few cases cannot be told apart from noise. The diagnosis estimates about 85 cases to detect a 10-point paired difference and about 220 for 5 points.

## Time and cost per case

Each figure is from the same single run or pass as its row above.

| Who | Model, date, runs, cases | Median seconds per finished case | Model calls | Tokens | Cost per case (USD) | Cost for all 36 cases (USD) |
|---|---|---|---|---|---|---|
| classifier_only | `openai/gpt-oss-20b`, 2026-11-29, 1 run, 36 cases | 0.6 | 36 | 25508 | $0.00009 | $0.0032 |
| classifier_assessor | `openai/gpt-oss-20b`, 2026-11-28, 1 run, 36 cases | not recorded | 78 | 102633 | $0.00030 | $0.0109 |
| full_pipeline | `openai/gpt-oss-20b`, 2026-11-29, 1 run + 8 cases carried over from an earlier run, 36 cases | 2.0 | 127 | 152823 | $0.00046 | $0.0166 |
| rater_1 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 40.0 | - | - | $0.0140 | $0.50 (36 x median) |
| rater_2 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 40.5 | - | - | $0.0141 | $0.51 (36 x median) |
| rater_3 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 40.0 | - | - | $0.0140 | $0.50 (36 x median) |

- **Model cost** is the run's measured input and output tokens at Groq's list price for `openai/gpt-oss-20b`, $0.075 / $0.3 per 1M input / output tokens (third-party price trackers, latest checked 2026-11-19; Groq's own page not read directly). It includes retries and failed cases, divided over all 36 cases. The runs themselves used Groq's free tier, so this is what they would cost on a paid key.
- **People cost** is the median time at **$1.26 an hour**: the Sri Lanka Department of Census and Statistics 2025 average gross monthly salary of Rs 65,325 (as reported in the press), over 173.3 working hours a month, at an assumed Rs 300 per USD. It is wages only: no overheads, training or supervision. An officer or caseworker may earn more; the cost scales linearly with the rate.
- Model seconds are time spent waiting for the provider only, and depend on its load and rate limits on that day. People timed themselves with a stopwatch.
- The model rows describe old code (see above); the current pipeline makes a similar number of calls, but this has not been re-measured.

## Limitations of each row

**classifier_only** (`openai/gpt-oss-20b`, 2026-11-29, 1 run, 36 cases)
- The classifier prompt has no severity rubric, unlike the multi-agent stages, so this is not the proposal's single-agent baseline (one prompt that carries the rubric).
- Classifier output varies between runs of the same prompt: `medium_si_01` changed type in re-runs, so one run can move a figure by a case (2.8 points).

**classifier_assessor** (`openai/gpt-oss-20b`, 2026-11-28, 1 run, 36 cases)
- Run a day before the others.
- Predates Fixes 1-3: the assessor read the untranslated source text and the classifier's red flags, and a recurring JSON slip failed 3 cases.

**full_pipeline** (`openai/gpt-oss-20b`, 2026-11-29, 1 run + 8 cases carried over from an earlier run, 36 cases)
- 8 of the 32 finished cases were carried over from an earlier run (`--resume`), so the row mixes two runs.
- Describes the code before Fixes 1-4 (2026-12-01) and before critic-v2/reviser-v3 and the critic gates (2026-12-04). It does not measure the current pipeline.
- 4 cases did not finish (3 assessor JSON slips, 1 off-schema reviser reply); they count as wrong here, although in production a failed analysis opens an officer case.

**rater_1** (person, sheet committed 2026-11-29, 1 pass, 36 cases)
- Self-timed with a stopwatch; not comparable with model latency.
- Decided escalation themselves from the written rule; the models' escalation is computed by code from their type, severity and red flags.

**rater_2** (person, sheet committed 2026-11-29, 1 pass, 36 cases)
- Self-timed with a stopwatch; not comparable with model latency.
- Decided escalation themselves from the written rule; the models' escalation is computed by code from their type, severity and red flags.

**rater_3** (person, sheet committed 2026-11-29, 1 pass, 36 cases)
- Self-timed with a stopwatch; not comparable with model latency.
- Decided escalation themselves from the written rule; the models' escalation is computed by code from their type, severity and red flags.

## Limitations of the whole benchmark

- 36 cases, 32 of them English; 2 Sinhala and 2 Tamil cases cannot support any per-language claim.
- Only 8 cases should escalate, so each miss moves escalation recall by 12.5%.
- Theft, indecent exposure, unsafe environment and other are not covered at all.
- One run per model row, on two different days; nothing here measures repeatability.
- Not included: the diagnosis's post-fix "composite" figures. They stitch together results from several runs and are leaked, so they are not a benchmark result.
