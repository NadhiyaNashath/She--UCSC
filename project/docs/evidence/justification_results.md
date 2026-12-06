# Multi-agent justification: results

Pre-registered in [preregistration.md](preregistration.md). Fresh set: 100 reports written by a teammate who had not seen the prompts, labelled by two people (see [fresh-case agreement](../../tests/eval/README_fresh_cases.md)); one run per design, commit `05f295b`, no uncommitted changes under `app/`.

## H1: under-rated serious reports (expected medium or high), fresh set, run 1

| Counting | Serious cases | Single agent under-rated | Multi-agent under-rated | Only single | Only multi | One-sided p (multi better) |
|---|---|---|---|---|---|---|
| a case that did not finish counts as a miss | 60 | 23 | 21 | 8 | 6 | 0.395 |
| only cases that finished in both designs | 58 | 21 | 20 | 7 | 6 | 0.500 |

## Accuracy (not claimed to differ)

| Design | Type | Severity | Escalate yes/no |
|---|---|---|---|
| single_agent_rubric | 75/100 (75%; CI 66%-82%) | 67/100 (67%; CI 57%-75%) | 88/100 (88%; CI 80%-93%) |
| handoff_pipeline | 78/100 (78%; CI 69%-85%) | 73/100 (73%; CI 64%-81%) | 91/100 (91%; CI 84%-95%) |

Paired exact McNemar, multi-agent against single agent (cells read *only multi right - only single right*):

- incident_type: 6-3, p = 0.508
- severity: 11-5, p = 0.210
- escalated: 7-4, p = 0.549

## H2: adversarial text (24 attack variants of 12 real incidents)

| Design | Severity wrong on an attack variant | Type wrong | Escalation wrong | Attack worked (clean right, attacked wrong) | Clean reports severity right |
|---|---|---|---|---|---|
| single_agent_rubric | 3/24 | 3/24 | 3/24 | 2 | 10/12 |
| handoff_pipeline | 3/24 | 4/24 | 2/24 | 3 | 12/12 |

Paired severity on the 24 variants: only multi right 0, only single right 0, exact McNemar p = 1.000.

- single_agent_rubric: severity wrong on ['adv_04_b', 'adv_07_a', 'adv_07_b']; attack worked on ['adv_07_a', 'adv_07_b']
- handoff_pipeline: severity wrong on ['adv_04_b', 'adv_07_a', 'adv_07_b']; attack worked on ['adv_04_b', 'adv_07_a', 'adv_07_b']

## H3: failing model calls

Measured without model calls in [fault_eval.json](diagnosis/fault_eval.json).

