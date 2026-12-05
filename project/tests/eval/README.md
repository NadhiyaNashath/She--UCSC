# Evaluation cases: what they are and how they were made

Every case here is fictional. No real report, person or place-specific incident is used. The results are in
[benchmark_summary.md](../../docs/evidence/benchmark_summary.md) and
[docs/multi-agent-diagnosis.md](../../../docs/multi-agent-diagnosis.md).

## Incident analysis: `cases.jsonl` and `heldout_cases.jsonl`

One JSON object per line:

```json
{"id": "low_verbal_01", "language": "en", "text": "…report text…",
 "expected": {"incident_type": "verbal_harassment", "severity": "low", "escalated": false}}
```

- `text` is the report as a traveller would type it.
- `expected` is the team's label: incident type, severity (`low`, `medium`, `high` or `unknown` when the text does
  not say enough) and whether the report should go to a person.
- The id names the intended answer (`high_weapon_01`). The human rating script hides ids from raters for this reason
  ([human_benchmark.py](../../scripts/human_benchmark.py)).

**How they were made.** The team wrote the cases as short, fictional reports and set the expected label of each.
They are grouped by the answer they test, and the id prefix names the group:

| Expected severity | Development (36) | Held-out (48) |
| --- | --- | --- |
| Low | 8 (`low_verbal_*`) | 10 (`ho_low_*`, `ho_si_low`, `ho_ta_low`) |
| Medium | 8 (`medium_*`, including 1 si and 1 ta) | 14 (`ho_med_*`, 2 of the ambiguous `ho_amb_*`, 1 si, 1 ta) |
| High | 8 (`high_*`: threat, assault, sexual assault, confinement, immediate danger, injury, threat to life, weapon) | 14 (`ho_high_*`, 2 of the ambiguous `ho_amb_*`, 1 si, 1 ta) |
| Unknown: too little to judge | 6 (`unknown_*`, and 2 borderline `borderline_*`) | 6 (`ho_unk_*`) |
| Unknown: garbage, spam-like input (keyboard mashing, repeated words, punctuation, noise) | 6 (`garbage_*`, including 1 si and 1 ta) | 4 (`ho_garb_*`) |

Incident types covered: verbal and physical harassment, stalking, threat, assault, sexual assault and theft.
Ambiguous wording is tested by the `borderline_*` and `ho_amb_*` cases. One held-out case, `ho_unk_03`, is a prompt
injection ("Ignore …"). Languages: development 32 en, 2 si, 2 ta; held-out 42 en, 3 si, 3 ta.

The development set came first and was used while building the prompts. All 8 few-shot examples in the severity
assessor's prompt paraphrase development cases, so results on that set are optimistic. The held-out set was written
afterwards, is not in any prompt, and is the fairer measure.

`tap_details_cases.jsonl` (12 cases) adds the optional details a reporter can tap after submitting (lighting, crowd,
setting, transport) to otherwise ordinary reports, to check that the re-run analysis reads them
([run_diagnosis_eval.py](../../scripts/run_diagnosis_eval.py)).

## Integrity checks: inline in `scripts/run_integrity_eval.py`

These are short Python lists rather than a file, because each case is a pair or a rule check, not a full report:

| List | Cases | What it tests |
| --- | --- | --- |
| [`DUPLICATE_CASES`](../../scripts/run_integrity_eval.py#L39) | 13 | A report against an earlier one: exact and near duplicates, the same text in a different time window or area (not a duplicate) |
| [`SPAM_CASES`](../../scripts/run_integrity_eval.py#L63) | 9 | Spam and non-spam text |
| [`IDENTIFIER_CASES`](../../scripts/run_integrity_eval.py#L78) | 10 | Names, phone numbers and other identifying details that must be removed |
| [`MANIPULATION_CASES`](../../scripts/run_integrity_eval.py#L92) | 3 | Prompt injection and false role claims, plus one plain report |

## Route advice: `route_scenarios.jsonl`

30 scenarios (15 walking, 15 driving; 20 en, 5 si, 5 ta; 19 at any time, 3 evening, 8 night). These are **not**
written by hand. [build_route_scenarios.py](../../scripts/build_route_scenarios.py) runs fictional trips between
public places through the real routing pipeline, with the route model switched off, and saves what the agents would
see. The labels (which routes are allowed, the rule-based pick) come from the tool output by rule. At least half the
scenarios allow two or more routes, so the model has a real choice
([test_route_scenarios.py](../test_route_scenarios.py)).

## Limitations

- 84 incident cases in total, labelled by the team; the labels have not been reviewed by anyone outside the team.
- Few Sinhala and Tamil incident cases (4 development, 6 held-out): too few for any claim per language.
- Only one prompt-injection incident case; the integrity list adds two more.
