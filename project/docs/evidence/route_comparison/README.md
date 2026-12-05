# Frozen route-system comparison

Status: 30/30 system outputs saved (complete).

- scenarios.md: clear requests and route tables.
- scenarios.json: immutable inputs, configuration, code hashes and freeze timestamp.
- results.csv: one row per named system per scenario, including delivered advice and execution status.
- results.json: full outputs, original provider messages and tool calls, checks, failures and timing.

single_agent uses one structured model call with all route facts plus deterministic checks/fallback. multi_agent uses the production route graph with tools, Integrity audit, one revision and fallback. Both use the same configured model and frozen route data. Ordinary no-report production cases skip the model in both implementations; those deterministic outputs are retained.

shown_advice is the output delivered by the existing evaluation implementation; advice and draft_advice retain its draft(s). Raw provider replies are kept in provider_calls. No output wording is edited to improve performance. HTTP and network errors remain in the evidence. The multi-agent graph fallback is used; no stored journey-summary override is available in these snapshots.

Requests are descriptions of the structured app inputs, not an added free-text prompt. See request_delivery in scenarios.json. The route data uses synthetic incident clusters. Elapsed times include controlled API pacing; they are not production latency measurements.

No A/B mapping or human ratings are generated at this stage.

From project, resume with `.\.venv\Scripts\python.exe scripts/run_frozen_route_comparison.py`. Use `--freeze-only` to inspect the frozen requests without API calls. Completed results are not rerun.

Column note: `pick` is the draft?s structured choice. When `source` is template/fallback, do not treat a rejected draft?s pick as the delivered recommendation; read `shown_advice`. Original provider messages and any failed HTTP calls remain in `results.json`.
