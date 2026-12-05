# Frozen route-system comparison

Status: 30/30 system outputs saved (complete).

- scenarios.md: clear requests and route tables.
- scenarios.json: immutable inputs, configuration, code hashes and freeze timestamp.
- results.csv: one row per named system per scenario, including delivered advice and execution status.
- results.json: full outputs, original provider messages and tool calls, checks, failures and timing.

single_agent uses one structured model call with all route facts plus deterministic checks/fallback. multi_agent uses the production route graph with tools, Integrity audit, one revision and fallback. Both use the same configured model and frozen route data. Ordinary no-report production cases skip the model in both implementations; those deterministic outputs are retained.

shown_advice is the output delivered by the existing evaluation implementation; advice and draft_advice retain its draft(s). Raw provider replies are kept in provider_calls. No output wording is edited to improve performance. HTTP and network errors remain in the evidence. The multi-agent graph fallback is used; no stored journey-summary override is available in these snapshots.

Requests are descriptions of the structured app inputs, not an added free-text prompt. See request_delivery in scenarios.json. The route data uses synthetic incident clusters. Elapsed times include controlled API pacing; they are not production latency measurements.

A/B blinding materials are now prepared. No human ratings have been generated.

From project, resume with `.\.venv\Scripts\python.exe scripts/run_frozen_route_comparison.py`. Use `--freeze-only` to inspect the frozen requests without API calls. Completed results are not rerun.

Column note: `pick` is the draft’s structured choice. When `source` is template/fallback, do not treat a rejected draft’s pick as the delivered recommendation; read `shown_advice`. Original provider messages and any failed HTTP calls remain in `results.json`.

## Human rating materials

Send each reviewer only these two files:

- `raters/task.html`: open in a browser; contains the requests, full route facts, and A/B advice side by side.
- A separate copy of `raters/blank_rater.csv`: 30 blank rows, one for each scenario/answer.

Keep `organizer/mapping.csv` and `organizer/blinding.json` private. The mapping
randomizes A/B per item and is fixed for all reviewers. Do not send the named
system results or configuration files with the blind task.

Use at least two independent reviewers per item, with fluent Sinhala and Tamil
coverage for those scenarios. Each reviewer fills yes/no/unsure for the four
questions; seconds is optional. Ask reviewers to return uniquely named files,
such as reviewer_1.csv and reviewer_2.csv. Do not edit their completed ratings.

## Collected human evaluation

The submitted files are `raters/rater1.csv` and `raters/rater2.csv`. Both reviewers
are fluent in English, Sinhala and Tamil, as confirmed by the project author
and recorded in `organizer/reviewers.csv`. Collection dates and independent
completion were not separately recorded. Both reviewers completed all 30 rows.

From `project`, regenerate the human reports and the route section beside the
incident results:

```powershell
.\.venv\Scripts\python.exe scripts/score_route_ratings.py --update-benchmark
```

Reports are in `human_results/`. The summary is in `../benchmark_summary.md`.
The command preserves reviewer inputs and the frozen system outputs. Sample
mode cannot update the human benchmark. The incident benchmark generator also
preserves the route section when refreshing its own results.

Rebuild the task with `scripts/build_route_rating_task.py` from project. It
reuses existing assignments, preserves the frozen inputs/outputs, and refuses
to overwrite a blank sheet containing reviewer entries.
