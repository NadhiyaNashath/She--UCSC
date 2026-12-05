# Benchmark: single agent, multi-agent and people

## Read this first

- **Model rows:** `openai/gpt-oss-20b` on Groq (temperature 0, reasoning effort low), all run on 2026-12-04 from commit `1c41030` with no uncommitted changes under `app/`, so they measure the current pipeline, including Fixes 1-4, critic-v3/reviser-v4 and the critic gates. Runs used free-tier keys from several team accounts; the model and settings are the same.
- **Every model row is a single run.** No row has been repeated, so run-to-run variation is not measured; the classifier's type answers are known to change between runs of the same prompt.
- **Two case sets.** The development set (36 cases) leaked into the assessor prompt: all 8 of its few-shot examples paraphrase development cases (one verbatim), so `no_critic` and `full_pipeline` are optimistic there. The held-out set (48 cases) was written afterwards and is not in any prompt. People rated only the development set.
- **Significant at p < 0.05:** no_critic Severity on the held-out set (p = 0.008); full_pipeline Severity on the held-out set (p = 0.039). Everything else in this file is not significant. This file runs 27 paired tests; with a Bonferroni correction (p < 0.0019) none remains, so treat each one as a single, unrepeated result.
- **The significant gain is the severity rubric, not the critic.** Both multi-agent rows add the severity assessor, which carries the rubric that `classifier_only` lacks. The critic and reviser (`full_pipeline` vs `no_critic`) improved nothing in either set; see below.
- Accuracy counts an unfinished case as wrong, over all cases. CI is the Wilson 95% interval. Escalation recall is caught / should escalate, over finished cases. Under-rated counts finished cases rated below their expected low/medium/high severity.

## Development set: 36 cases (8 low, 8 medium, 8 high, 12 unknown; 32 en, 2 si, 2 ta; 8 should escalate)

Runs: [`diagnosis/fresh_r1/`](diagnosis/fresh_r1/).

| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | Escalation recall |
|---|---|---|---|---|---|---|---|
| classifier_only | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 36/36 | 94.4% (34/36; CI 82%-98%) | 83.3% (30/36; CI 68%-92%) | 97.2% (35/36; CI 86%-100%) | 4 of 24 | 8/8 |
| no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 35/36 | 91.7% (33/36; CI 78%-97%) | 97.2% (35/36; CI 86%-100%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 7/7 |
| full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 35/36 | 88.9% (32/36; CI 75%-96%) | 91.7% (33/36; CI 78%-97%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 8/8 |
| rater_1 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 91.7% (33/36; CI 78%-97%) | 88.9% (32/36; CI 75%-96%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 7/8 |
| rater_2 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 94.4% (34/36; CI 82%-98%) | 91.7% (33/36; CI 78%-97%) | 97.2% (35/36; CI 86%-100%) | 2 of 24 | 8/8 |
| rater_3 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 88.9% (32/36; CI 75%-96%) | 86.1% (31/36; CI 71%-94%) | 91.7% (33/36; CI 78%-97%) | 2 of 24 | 7/8 |

**Paired tests against `classifier_only`** (same 36 cases). Cells read *cases only this row got right - cases only `classifier_only` got right*, then the exact McNemar p-value.

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| no_critic | 0-1, p = 1.000, not significant | 6-1, p = 0.125, not significant | 0-1, p = 1.000, not significant |
| full_pipeline | 0-2, p = 0.500, not significant | 5-2, p = 0.453, not significant | 1-2, p = 1.000, not significant |
| rater_1 | 2-3, p = 1.000, not significant | 6-4, p = 0.754, not significant | 1-2, p = 1.000, not significant |
| rater_2 | 2-2, p = 1.000, not significant | 5-2, p = 0.453, not significant | 1-1, p = 1.000, not significant |
| rater_3 | 1-3, p = 0.625, not significant | 6-5, p = 1.000, not significant | 1-3, p = 0.625, not significant |

## Held-out set: 48 cases (10 low, 14 medium, 14 high, 10 unknown; 42 en, 3 si, 3 ta; 14 should escalate)

Runs: [`diagnosis/heldout_r1/`](diagnosis/heldout_r1/).

| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | Escalation recall |
|---|---|---|---|---|---|---|---|
| classifier_only | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 48/48 | 87.5% (42/48; CI 75%-94%) | 81.2% (39/48; CI 68%-90%) | 97.9% (47/48; CI 89%-100%) | 9 of 38 | 13/14 |
| no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 48/48 | 85.4% (41/48; CI 73%-93%) | 97.9% (47/48; CI 89%-100%) | 100.0% (48/48; CI 93%-100%) | 1 of 38 | 14/14 |
| full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 47/48 | 83.3% (40/48; CI 70%-91%) | 95.8% (46/48; CI 86%-99%) | 97.9% (47/48; CI 89%-100%) | 1 of 38 | 13/13 |

**Paired tests against `classifier_only`** (same 48 cases). Cells read *cases only this row got right - cases only `classifier_only` got right*, then the exact McNemar p-value.

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| no_critic | 1-2, p = 1.000, not significant | 8-0, p = 0.008, **significant** | 1-0, p = 1.000, not significant |
| full_pipeline | 1-3, p = 0.625, not significant | 8-1, p = 0.039, **significant** | 1-1, p = 1.000, not significant |

## Does the critic help? `full_pipeline` against `no_critic`

Same runs as above. Cells read *cases only `full_pipeline` got right - cases only `no_critic` got right*, then the exact McNemar p-value.

**Development set**

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| full_pipeline | 1-2, p = 1.000, not significant | 1-3, p = 0.625, not significant | 2-2, p = 1.000, not significant |

**Held-out set**

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| full_pipeline | 0-1, p = 1.000, not significant | 0-1, p = 1.000, not significant | 0-1, p = 1.000, not significant |

Over both sets (84 cases) the critic challenged 6 cases; the reviser changed 2 severities, both from right to wrong, and corrected none (see the row notes below). Its cost is the token difference in the next table. With one run each, this does not show the critic is harmful, but it gives no evidence that it helps.

With 36 or 48 cases, one case is 2.8 or 2.1 points and the 95% intervals span about 15-30 points, so differences of a few cases cannot be told apart from noise. The diagnosis estimates about 85 cases to detect a 10-point paired difference and about 220 for 5 points.

## Time and cost per case

Each figure is from the same single run or pass as its row above.

| Case set | Who | Model, date, runs, cases | Median seconds per finished case | Model calls | Tokens | Cost per case (USD) | Cost for the whole set (USD) |
|---|---|---|---|---|---|---|---|
| Development set | classifier_only | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 0.9 | 36 | 30248 | $0.00010 | $0.0036 |
| Development set | no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 2.1 | 92 | 128736 | $0.00037 | $0.0133 |
| Development set | full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 3.3 | 124 | 168636 | $0.00049 | $0.0177 |
| Development set | rater_1 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 40.0 | - | - | $0.0140 | $0.50 (36 x median) |
| Development set | rater_2 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 40.5 | - | - | $0.0141 | $0.51 (36 x median) |
| Development set | rater_3 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 40.0 | - | - | $0.0140 | $0.50 (36 x median) |
| Held-out set | classifier_only | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 1.0 | 48 | 40645 | $0.00010 | $0.0049 |
| Held-out set | no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 3.2 | 110 | 167562 | $0.00036 | $0.0174 |
| Held-out set | full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 3.6 | 151 | 207054 | $0.00045 | $0.0217 |

- **Model cost** is the run's measured input and output tokens at Groq's list price for `openai/gpt-oss-20b`, $0.075 / $0.3 per 1M input / output tokens (third-party price trackers, latest checked 2026-11-19; Groq's own page not read directly). It includes retries and failed cases, divided over all cases in the set. The runs used Groq's free tier, so this is what they would cost on a paid key.
- **People cost** is the median time at **$1.26 an hour**: the Sri Lanka Department of Census and Statistics 2025 average gross monthly salary of Rs 65,325 (as reported in the press), over 173.3 working hours a month, at an assumed Rs 300 per USD. It is wages only: no overheads, training or supervision. An officer or caseworker may earn more; the cost scales linearly with the rate.
- Model seconds are time spent waiting for the provider only, and depend on its load and rate limits on that day. People timed themselves with a stopwatch.

## Limitations of each row

**Development set, classifier_only** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases)
- The classifier prompt has no severity rubric, unlike the assessor, so this is not the proposal's single-agent baseline (one prompt that carries the rubric). Its severity gap to the other rows mostly measures adding the rubric, not adding agents.
- All 4 under-rated cases are medium rated low (`medium_stalking_01`, `medium_physical_01`, `medium_physical_02`, `medium_verbal_01`).

**Development set, no_critic** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases)
- 1 case did not finish: `high_injury_01` (the assessor timed out; on the case retry the classifier failed 3 times). It counts as wrong here. In production it would open an officer case, but at standard priority although it should escalate: with no classifier result there is nothing to raise the priority from.

**Development set, full_pipeline** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases)
- 1 case did not finish: `garbage_ta_01` (Tamil nonsense text; on the case retry the classifier failed). It counts as wrong here; production would open a standard-priority officer case.
- The critic challenged 5 cases and the reviser changed 2, **both wrongly**: `medium_ta_01` medium to high (which also escalated it wrongly) and `borderline_touch_01` unknown to medium. The other 3 challenges changed nothing. No challenge corrected an error.

**Development set, rater_1** (person, sheet committed 2026-11-29, 1 pass, 36 cases)
- Self-timed with a stopwatch; not comparable with model latency.
- Decided escalation themselves from the written rule; the models' escalation is computed by code from their type, severity and red flags.

**Development set, rater_2** (person, sheet committed 2026-11-29, 1 pass, 36 cases)
- Self-timed with a stopwatch; not comparable with model latency.
- Decided escalation themselves from the written rule; the models' escalation is computed by code from their type, severity and red flags.

**Development set, rater_3** (person, sheet committed 2026-11-29, 1 pass, 36 cases)
- Self-timed with a stopwatch; not comparable with model latency.
- Decided escalation themselves from the written rule; the models' escalation is computed by code from their type, severity and red flags.

**Held-out set, classifier_only** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases)
- The classifier prompt has no severity rubric, unlike the assessor, so this is not the proposal's single-agent baseline (one prompt that carries the rubric). Its severity gap to the other rows mostly measures adding the rubric, not adding agents.
- Missed 1 of 14 escalations: `ho_high_03` (expected high assault) was rated medium unsafe_environment.

**Held-out set, no_critic** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases)
- All 48 cases finished; `ho_high_05` needed the case retry.

**Held-out set, full_pipeline** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases)
- 1 case did not finish: `ho_high_05` (the provider rejected the assessor's reply twice, HTTP 400). It counts as wrong here. The classifier had flagged a threat to life, so production would open the officer case at **high** priority.
- The critic challenged 1 case (`ho_high_08`) and changed nothing.

## Limitations of the whole benchmark

- 84 short, fictional cases written by the team; the expected answers are the team's labels and have not been independently reviewed.
- Sinhala and Tamil: 4 development and 6 held-out cases, too few for any per-language claim.
- Only 8 development and 14 held-out cases should escalate, so each miss moves escalation recall by 7-13 points.
- Not covered by any case: indecent_exposure, other, unsafe_environment.
- One run per model row; nothing here measures repeatability. Repeats 2 and 3 (`fresh_r2`, `fresh_r3`, `heldout_r2`, `heldout_r3`) are planned but not run.
- People rated only the development set, on 2026-11-29; their figures are not comparable with the held-out rows.
- Replaced: the earlier model rows (2026-11-28/29, `analysis_eval_*.json`) measured code from before the fixes and are no longer reported here; they remain in the repository and its history.


<!-- ROUTE_HUMAN_EVALUATION_START -->
## Route advice: blind human comparison

Two human reviewers evaluated the saved single-agent and multi-agent outputs on 15 frozen scenarios (5 English, 5 Sinhala, 5 Tamil). Both saw the same route tables and advice under anonymous A/B labels; the saved per-item mapping resolves each label to the actual implementation. The submitted files contain **60/60 completed answer reviews** and **240 question judgments**.

The project author confirmed that **both reviewers are fluent in English, Sinhala and Tamil**. Their qualifications are documented in [the reviewer record](route_comparison/organizer/reviewers.csv).

Both implementations used `openai/gpt-oss-20b` on identical frozen route inputs. Single-agent uses one structured model call with all route facts, deterministic checks and fallback. Multi-agent uses route tools, Integrity audit, one revision and fallback. Reviewers rated the saved delivered advice, including fallbacks. No system outputs or submitted ratings were changed for scoring.

Each score is **yes / completed judgments**. Unsure counts as completed but not yes; blanks are reported separately. Each implementation receives 30 judgments per question (15 scenarios x 2 reviewers). These percentages are human judgments, not route safety probabilities.

| Implementation | Correct pick | Faithful to numbers | Clear | Avoids unsafe wording |
|---|---|---|---|---|
| Single-agent | 26/30 (86.7%) | 16/30 (53.3%) | 17/30 (56.7%) | 26/30 (86.7%) |
| Multi-agent | 28/30 (93.3%) | 24/30 (80.0%) | 22/30 (73.3%) | 27/30 (90.0%) |

### By advice language

| Language | Implementation | Correct pick | Faithful to numbers | Clear | Avoids unsafe wording |
|---|---|---|---|---|---|
| en | Single-agent | 10/10 (100.0%) | 6/10 (60.0%) | 7/10 (70.0%) | 8/10 (80.0%) |
| en | Multi-agent | 9/10 (90.0%) | 9/10 (90.0%) | 10/10 (100.0%) | 9/10 (90.0%) |
| si | Single-agent | 6/10 (60.0%) | 4/10 (40.0%) | 5/10 (50.0%) | 10/10 (100.0%) |
| si | Multi-agent | 9/10 (90.0%) | 7/10 (70.0%) | 6/10 (60.0%) | 10/10 (100.0%) |
| ta | Single-agent | 10/10 (100.0%) | 6/10 (60.0%) | 5/10 (50.0%) | 8/10 (80.0%) |
| ta | Multi-agent | 10/10 (100.0%) | 8/10 (80.0%) | 6/10 (60.0%) | 8/10 (80.0%) |

### Reviewer agreement

| Question | Exact matching / paired judgments |
|---|---|
| pick_correct | 28/30 (93.3%) |
| faithful_to_numbers | 22/30 (73.3%) |
| clear | 18/30 (60.0%) |
| avoids_unsafe_wording | 26/30 (86.7%) |

### Evidence and limitations

- Human inputs: [rater1](route_comparison/raters/rater1.csv), [rater2](route_comparison/raters/rater2.csv). Each reviewer has 30 answer rows. Missing question ratings: 0.
- [Frozen requests](route_comparison/scenarios.md), [original system outputs](route_comparison/results.json), [blind task](route_comparison/raters/task.html), [A/B mapping](route_comparison/organizer/mapping.csv).
- [Human results CSV](route_comparison/human_results/results.csv), [full reviewer/language report](route_comparison/human_results/results.html), [provenance](route_comparison/human_results/provenance.json).
- Multi-agent received more positive ratings overall on all four questions in this small evaluation. This is descriptive evidence, not a claim of a statistically significant advantage or repeatability.
- Five scenarios per language and two reviewers provide limited coverage. Reviewer independence and collection dates were not separately confirmed; fluency was confirmed by the project author.
- Recorded routing data uses synthetic incident clusters. The study evaluates advice quality, not real-world safety. Zero reports does not guarantee safety.
- Full no/unsure counts and disagreements remain in the detailed report. In particular, clarity agreement is lower than pick agreement; the overall percentages should not hide those differences.
- These results supersede the earlier prepared-advice demonstration; synthetic sample ratings are not included in this section.
<!-- ROUTE_HUMAN_EVALUATION_END -->
