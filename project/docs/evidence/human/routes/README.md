# Route advice human evaluation

This package reports the two submitted human-reviewer files on the prepared
route-advice task. It contains 15 scenarios (five per language: English, Sinhala,
Tamil), two anonymous answers per scenario, and four questions per answer.
Two reviewers provide 60 answer reviews and 240 question judgments.

## Files to review

- `task.md`: the scenarios, route tables, anonymous advice, and rating questions.
- `rater1.csv`, `rater2.csv`: submitted reviewer records, preserved unchanged.
- `mapping.csv`: the answer-set identity behind A/B for each scenario.
- `results.csv`: scores and yes/no/unsure/missing counts.
- `results.html`: readable report, including language breakdowns and agreement.
- `results.md`: the same report in Markdown.
- `provenance.json`: input checksums and collection information available to us.

## Method and interpretation

Each reviewer answers yes, no, or unsure for correct route choice, numerical
faithfulness, clarity, and avoidance of unsafe wording. Answers are grouped by
the item-level mapping. Percentages are yes / completed judgments x 100.
Unsure is completed but not yes; missing answers are reported separately.

Both sets received 86.7% for correct picks, 86.7% for numerical faithfulness,
96.7% for clarity, and 83.3% for avoidance of unsafe wording. These identical
overall scores do not demonstrate an advantage for either answer set.

The project author identified the submitted files as real human responses.
The advice itself was prepared for this task; it is not documented output from
two named system runs. Reviewer language qualifications, independence, and
collection dates were not recorded in these files. These limitations belong
in the submitted report. This is a human evaluation of prepared advice, not
evidence of comparative AI-system performance or real-world route safety.
No assistant-generated ratings are presented as human responses.

## Reproduce

From `project`:

```powershell
.\.venv\Scripts\python.exe scripts/score_route_ratings.py
```

The command reads the submitted records and mapping and regenerates the three
results files. It makes no model calls and does not modify reviewer ratings.
The route section in `../../benchmark_summary.md` is preserved when the
incident benchmark is regenerated.
