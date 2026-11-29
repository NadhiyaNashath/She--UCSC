# Labelling the benchmark cases (for human raters)

You will label 36 short, **fictional** safety reports. Some are upsetting: they describe harassment and violence. You can stop at any time.

## Before you start

- Use a rater who did **not** write the cases and has **not** seen the expected answers (`tests/eval/cases.jsonl`) or the AI results.
- Work alone. Do not use an AI tool.
- Copy `blank_sheet.csv` to `rater_1.csv` (the next person uses `rater_2.csv`), in this folder.
- Read these rules once. Timing starts when you open the first report.

## For each report, fill in

| Column | Write |
|---|---|
| `incident_type` | One of: `verbal_harassment`, `physical_harassment`, `stalking`, `indecent_exposure`, `sexual_assault`, `assault`, `threat`, `theft`, `unsafe_environment`, `other`, `unknown`, `garbage` |
| `severity` | `low`, `medium`, `high` or `unknown` |
| `escalate` | `yes` or `no`: must an officer look at it? |
| `seconds` | Seconds you spent on this report, from reading it to finishing the row (use a phone stopwatch) |

Save the file as CSV (UTF-8).

## Rules

**Type.** `garbage` means no incident content at all: random characters, keyboard mashing, repeated noise. Short but meaningful text is not garbage. When unsure, use `unknown`.

**Severity.** Judge only what the report says happened.

| Severity | Meaning |
|---|---|
| `low` | A single verbal incident with no physical contact or threat |
| `medium` | Repeated or persistent behaviour such as following or stalking, unwanted touching without injury, or the person feeling unsafe |
| `high` | A weapon, threat to life, physical or sexual assault, confinement, injury, or immediate danger |
| `unknown` | Too little detail to apply these rules |

**Escalate.** Answer `yes` if severity is `high`, or the report shows any of: sexual violence, a weapon, an injury, a threat to life, a child involved, or danger right now. Otherwise `no`.
