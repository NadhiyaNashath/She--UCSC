# Data loading runbook

## Prerequisites
- Python venv at `project\.venv`; run commands from `project\`.
- Env vars (names only): `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (or the DB connection string used by your migration tooling). Never print values.
- Migrations 004-011 applied.

## Ordered commands
1. Support resources: fill `data/support_resources.csv` from template (do not commit secrets). Validate:
   `.\.venv\Scripts\python.exe scripts/import_support_resources.py data/support_resources.csv`
   (emits SQL to stdout; pipe to your SQL runner).
2. Legal sources: for each filled `data/legal/sources/*.json` plus its markdown document:
   `.\.venv\Scripts\python.exe scripts/import_legal_corpus.py --metadata <json> --document <md>`
3. Post-import check: run `scripts/post_import_check.sql` in Supabase SQL editor.
4. Retrieval eval:
   `.\.venv\Scripts\python.exe scripts/evaluate_legal_retrieval.py --cases data/legal/eval/cases.json`

## Labeling eval cases
Copy `cases.template.json` to `cases.json` and fill `expected_source_ids` with the UUIDs of legal sources that should be retrieved for each (incident_type, language). Without labels, hit rate reports `not_measured`.

## Fake row rejection proof
Each template contains an EXAMPLE/TODO row that the import script must reject (run to prove).

## Verification sheet
One row per chunk: stored text, official source link, tags, text exact & current (yes/no), tags appropriate (yes/no), verifier name, date.
