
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



From the `project` directory, run:

```powershell
.\.venv\Scripts\python.exe scripts/human_benchmark.py score
```

This generates `comparison.csv` in this folder and refreshes
`../benchmark_summary.md` using the saved model results and reviewer files.
No AI calls are made and reviewer answers are not changed. Accuracy is against
the benchmark's expected answers, not a majority vote of reviewers. Accuracy
uses all 36 cases, with the count and a Wilson 95% interval in brackets, and
every row is paired against `classifier_only` with an exact McNemar test.
