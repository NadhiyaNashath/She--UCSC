# Benchmark: single agent, multi-agent and people

## Read this first

- **Model rows:** `openai/gpt-oss-20b` on Groq (temperature 0, reasoning effort low). development set classifier_only, development set no_critic, development set full_pipeline, held-out set classifier_only, held-out set no_critic, held-out set full_pipeline: run 2026-12-04 from commit `1c41030` with no uncommitted changes under `app/`; held-out set, v3 prompts single_agent_rubric, held-out set, v3 prompts verified_pipeline: run 2026-12-05 from commit `17b67c9` with uncommitted changes under `app/`; held-out set single_agent_rubric: run 2026-12-05 from commit `17b67c9` with no uncommitted changes under `app/`. Runs used free-tier keys from several team accounts; the model and settings are the same.
- **Every model row is a single run.** No row has been repeated, so run-to-run variation is not measured; the classifier's type answers are known to change between runs of the same prompt.
- **Two case sets.** The development set (36 cases) leaked into the assessor prompt: all 8 of its few-shot examples paraphrase development cases (one verbatim), so `no_critic` and `full_pipeline` are optimistic there. The held-out set (48 cases) was written afterwards and is not in any prompt. People rated only the development set.
- **Significant at p < 0.05:** single_agent_rubric Severity on the held-out set (p = 0.004); no_critic Severity on the held-out set (p = 0.008); full_pipeline Severity on the held-out set (p = 0.039). Everything else in this file is not significant. This file runs 39 paired tests; with a Bonferroni correction (p < 0.0013) none remains, so treat each one as a single, unrepeated result.
- **The significant gain is the severity rubric, not more agents.** `classifier_only` has no rubric. Given the same rubric in one call, the single agent (`single_agent_rubric`, held-out set only) matched the multi-agent rows on severity and escalation with about a third of the tokens; see *Single agent with the rubric against multi-agent*. The critic and reviser (`full_pipeline` vs `no_critic`) improved nothing in either set.
- **Held-out set, v3 prompts** reruns the same 48 cases after the 2026-12-05 changes (type definitions, one rubric sentence on sexual touching, the garbage rule, and the verifier in place of the critic). Those changes were written after reading the held-out errors, so treat that section as a check that the fixes work, not as unseen-data accuracy.
- Accuracy counts an unfinished case as wrong, over all cases. CI is the Wilson 95% interval. Escalation recall is caught / should escalate, over finished cases. Under-rated counts finished cases rated below their expected low/medium/high severity. *Sent to a person on disagreement* counts reports `verified_pipeline` routed to an officer at standard priority because its agents disagreed (not counted as escalated); *Reached nobody* counts finished reports that should escalate but were neither escalated nor sent to a person.

## Development set: 36 cases (8 low, 8 medium, 8 high, 12 unknown; 32 en, 2 si, 2 ta; 8 should escalate)

Runs: [`diagnosis/fresh_r1/`](diagnosis/fresh_r1/).

| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | Escalation recall | Sent to a person on disagreement | Reached nobody |
|---|---|---|---|---|---|---|---|---|---|
| classifier_only | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 36/36 | 94.4% (34/36; CI 82%-98%) | 83.3% (30/36; CI 68%-92%) | 97.2% (35/36; CI 86%-100%) | 4 of 24 | 8/8 | - | 0 |
| no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 35/36 | 91.7% (33/36; CI 78%-97%) | 97.2% (35/36; CI 86%-100%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 7/7 | - | 0 |
| full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 36 cases | 35/36 | 88.9% (32/36; CI 75%-96%) | 91.7% (33/36; CI 78%-97%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 8/8 | - | 0 |
| rater_1 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 91.7% (33/36; CI 78%-97%) | 88.9% (32/36; CI 75%-96%) | 94.4% (34/36; CI 82%-98%) | 0 of 24 | 7/8 | - | 1 |
| rater_2 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 94.4% (34/36; CI 82%-98%) | 91.7% (33/36; CI 78%-97%) | 97.2% (35/36; CI 86%-100%) | 2 of 24 | 8/8 | - | 0 |
| rater_3 | person, sheet committed 2026-11-29, 1 pass, 36 cases | 36/36 | 88.9% (32/36; CI 75%-96%) | 86.1% (31/36; CI 71%-94%) | 91.7% (33/36; CI 78%-97%) | 2 of 24 | 7/8 | - | 1 |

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

| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | Escalation recall | Sent to a person on disagreement | Reached nobody |
|---|---|---|---|---|---|---|---|---|---|
| classifier_only | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 48/48 | 91.7% (44/48; CI 80%-97%) | 81.2% (39/48; CI 68%-90%) | 97.9% (47/48; CI 89%-100%) | 9 of 38 | 13/14 | - | 1 |
| single_agent_rubric | `openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases | 48/48 | 85.4% (41/48; CI 73%-93%) | 100.0% (48/48; CI 93%-100%) | 100.0% (48/48; CI 93%-100%) | 0 of 38 | 14/14 | - | 0 |
| no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 48/48 | 89.6% (43/48; CI 78%-95%) | 97.9% (47/48; CI 89%-100%) | 100.0% (48/48; CI 93%-100%) | 1 of 38 | 14/14 | - | 0 |
| full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 47/48 | 87.5% (42/48; CI 75%-94%) | 95.8% (46/48; CI 86%-99%) | 97.9% (47/48; CI 89%-100%) | 1 of 38 | 13/13 | - | 0 |

**Paired tests against `classifier_only`** (same 48 cases). Cells read *cases only this row got right - cases only `classifier_only` got right*, then the exact McNemar p-value.

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| single_agent_rubric | 1-4, p = 0.375, not significant | 9-0, p = 0.004, **significant** | 1-0, p = 1.000, not significant |
| no_critic | 1-2, p = 1.000, not significant | 8-0, p = 0.008, **significant** | 1-0, p = 1.000, not significant |
| full_pipeline | 1-3, p = 0.625, not significant | 8-1, p = 0.039, **significant** | 1-1, p = 1.000, not significant |

## Held-out set, v3 prompts: 48 cases (10 low, 14 medium, 14 high, 10 unknown; 42 en, 3 si, 3 ta; 14 should escalate)

Runs: [`diagnosis/heldout_v3_r1/`](diagnosis/heldout_v3_r1/).

| Who | Model, date, runs, cases | Finished | Type | Severity | Escalate yes/no | Under-rated | Escalation recall | Sent to a person on disagreement | Reached nobody |
|---|---|---|---|---|---|---|---|---|---|
| single_agent_rubric | `openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases | 48/48 | 97.9% (47/48; CI 89%-100%) | 95.8% (46/48; CI 86%-99%) | 100.0% (48/48; CI 93%-100%) | 2 of 38 | 14/14 | 0/48 | 0 |
| verified_pipeline | `openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases | 48/48 | 97.9% (47/48; CI 89%-100%) | 100.0% (48/48; CI 93%-100%) | 100.0% (48/48; CI 93%-100%) | 0 of 38 | 14/14 | 1/48 | 0 |

## Single agent with the rubric against multi-agent

The proposal's comparison (claim c27): one call against the multi-agent pipeline, same model, cases, escalation rule and scoring. Cells read *cases only this row got right - cases only `single_agent_rubric` got right*, then the exact McNemar p-value.

**Held-out set**

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| no_critic | 5-3, p = 0.727, not significant | 0-1, p = 1.000, not significant | 0-0, p = 1.000, not significant |
| full_pipeline | 5-4, p = 1.000, not significant | 0-2, p = 0.500, not significant | 0-1, p = 1.000, not significant |

**Held-out set, v3 prompts**

| Who | Type | Severity | Escalate yes/no |
|---|---|---|---|
| verified_pipeline | 0-0, p = 1.000, not significant | 2-0, p = 0.500, not significant | 0-0, p = 1.000, not significant |

On the held-out set the single agent got every severity and escalation right and finished every case. The multi-agent rows got 1-2 more incident types right, mostly because 3 of the single agent's type errors are gibberish reports relabelled by the confidence safeguard (see its row notes). No difference is significant. The single agent made 1 call per case against about 2.3 (`no_critic`) and 3.1 (`full_pipeline`), and used 28-34% of their tokens. This is one run on 48 cases; it does not show the two are equal, only that the multi-agent pipeline showed no measurable benefit here.

With the v3 prompts, both rows got 47 of 48 types right. The verifier pipeline got every severity and escalation right; the single agent got severity wrong on 2 cases (`ho_med_06` and `ho_amb_03` rated low), although both still had the right escalation decision. In `ho_med_06` the verifier worked as intended: the assessor and the verifier disagreed, the higher (correct) severity was kept and the report was also sent to a person. That was the only report sent to a person (1 of 48), and no report that should escalate reached nobody. No difference is significant, and the verifier pipeline used about 3 calls per case and 3.1 times the single agent's tokens (including the attempts the rate limit refused). One run, on cases the prompts were tuned against.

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
| Held-out set | single_agent_rubric | `openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases | 1.3 | 48 | 57328 | $0.00015 | $0.0074 |
| Held-out set | no_critic | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 3.2 | 110 | 167562 | $0.00036 | $0.0174 |
| Held-out set | full_pipeline | `openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases | 3.6 | 151 | 207054 | $0.00045 | $0.0217 |
| Held-out set, v3 prompts | single_agent_rubric | `openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases | 3.9 | 48 | 76091 | $0.00018 | $0.0087 |
| Held-out set, v3 prompts | verified_pipeline | `openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases | 4.3 | 146 | 235409 | $0.00052 | $0.0249 |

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
- Missed 1 of 14 escalations: `ho_high_03` (expected high unsafe_environment) was rated medium unsafe_environment: right type, severity too low.

**Held-out set, single_agent_rubric** (`openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases)
- The proposal's single-agent baseline: one call whose prompt is the classifier prompt plus the assessor's seven-factor checklist and severity rubric, copied verbatim ([single_agent_rubric.py](../../scripts/single_agent_rubric.py)). The assessor's 8 few-shot examples are not included. Same model, settings, escalation rule and scoring as the other rows.
- Run a day after the other rows, from a later commit; the analysis prompts and code the other rows use are unchanged between the two commits (same prompt hashes in run_config).
- 3 of its type errors are gibberish cases (`ho_garb_01` to `_03`): the model answered garbage but with confidence 0.0, and the production safeguard turns garbage below 0.8 confidence into unknown. `classifier_only` lost `ho_garb_04` the same way. The prompt does not say what confidence measures.

**Held-out set, no_critic** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases)
- All 48 cases finished; `ho_high_05` needed the case retry.

**Held-out set, full_pipeline** (`openai/gpt-oss-20b`, 2026-12-04, 1 run, 48 cases)
- 1 case did not finish: `ho_high_05` (the provider rejected the assessor's reply twice, HTTP 400). It counts as wrong here. The classifier had flagged a threat to life, so production would open the officer case at **high** priority.
- The critic challenged 1 case (`ho_high_08`) and changed nothing.

**Held-out set, v3 prompts, single_agent_rubric** (`openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases)
- Prompts `analysis-v3` and `severity-assessor-v3`, written on 2026-12-05 after the `heldout_r1` errors had been read, so this set is no longer unseen for these rows and their accuracy is optimistic. Run from uncommitted changes on top of commit `17b67c9`.
- `ho_med_06` (wrist grabbed to stop her leaving) was rated low, not medium.
- `ho_amb_03` (bag snatch) was labelled physical_harassment and rated low; it still escalated, on the injury red flag.

**Held-out set, v3 prompts, verified_pipeline** (`openai/gpt-oss-20b`, 2026-12-05, 1 run, 48 cases)
- Prompts `analysis-v3` and `severity-assessor-v3`, written on 2026-12-05 after the `heldout_r1` errors had been read, so this set is no longer unseen for these rows and their accuracy is optimistic. Run from uncommitted changes on top of commit `17b67c9`.
- Classifier, severity assessor and the `single_agent_rubric` call as an independent verifier; no critic. On disagreement the higher severity is kept and the report goes to an officer at standard priority (reason `reviewer_disagreement`); the type stays the classifier's. Assessor failures fall back to the verifier's severity; none happened in this run.
- Run in two parts: the first key reached the free-tier daily limit after 33 cases (3 refused mid-case), and the remaining 15 were finished with `--resume` on a second team key, same configuration. The token count includes the refused attempts.
- 1 report sent to a person: `ho_med_06`. The assessor said medium and the verifier low; medium was kept, which is the expected answer.
- `ho_amb_03` (bag snatch) was labelled assault (verifier: physical_harassment). The types disagreed, but the report had already escalated on the injury red flag and high severity, so no extra review was added.

## Limitations of the whole benchmark

- 84 short, fictional cases written by the team; the expected answers are the team's labels and have not been independently reviewed.
- Two held-out labels were changed on 2026-12-05, after the runs had been read: `ho_high_03` (taxi driver locking the doors) from assault to unsafe_environment, and `ho_amb_04` (followed, "knows where I live") from threat to stalking. Every row is scored against the corrected labels; each model row gained the same 2 type answers, so the comparison between rows is unchanged.
- Sinhala and Tamil: 4 development and 6 held-out cases, too few for any per-language claim.
- Only 8 development and 14 held-out cases should escalate, so each miss moves escalation recall by 7-13 points.
- Not covered by any case: indecent_exposure, other.
- One run per model row; nothing here measures repeatability. Repeats 2 and 3 (`fresh_r2`, `fresh_r3`, `heldout_r2`, `heldout_r3`) are planned but not run.
- The v3 prompts were tuned against the held-out cases and have not been run on the development set or on new unseen cases; a fresh held-out set written by someone who has not seen these results is needed before claiming their accuracy.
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
