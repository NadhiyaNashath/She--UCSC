# Changelog: Incident Analysis Tools (`lookup_support_resources` & `lookup_legal_info`)

## Added
- **Generic opt-in tool framework** (`app/agents/incident_analysis/tool_framework.py`) with strict Pydantic enum-only arguments, forbidden-field checks, 3-step / 90s caps, and unlinkable audit logging (`008_incident_analysis_tool_audit.sql`, `tool_audit.py`).
- **Support resources lookup** (`app/modules/support_resources/`, `009_support_resources.sql`, `scripts/import_support_resources.py`) behind default-off `REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`, plus mandatory emergency lookups for `in_danger_now` / `threat_to_life`.
- **Legal info lookup** (`app/modules/legal_info/`, `010_legal_info_corpus.sql`, `scripts/import_legal_corpus.py`, `scripts/evaluate_legal_retrieval.py`) behind default-off `REPORT_TOOL_LEGAL_INFO_ENABLED`, with tag-match scoring (`>= 0.5`), verbatim citations, fixed `si`/`ta`/`en` notices, and code-level rejection of ungrounded legal text in `summary_en`.
- **Analysis referral persistence** (`011_analysis_referrals.sql`, `IncidentAnalysisOutput` referral/citation fields, `save_report_analysis_references` RPC) storing only verified resource/legal IDs and categories.
- **Computed-on-request reporter guidance** (`app/agents/incident_analysis/guidance.py`, `GET /reports/{report_id}/guidance`) returning verified support cards and legal passages in the reporter's language with the fixed legal-information notice.
- **Routing interface doc** (`docs/routing-analysis-interface.md`) and integration/escalation/privacy/failure/multilingual test suite (`tests/test_reporting_tools_integration.py`).

## Still Stub / Unimplemented
- Similar-case lookup tool (owned by teammate).
- Authority case management workflows, hotspot clustering, and route-risk scoring.
- Follow-up question generation/answers (`POST /reports/{id}/followup`).
- Durable background job queue (currently FastAPI `BackgroundTasks` + stale sweep).

## Limitations
- All tests use mocked repositories and fake tool analysts/classifiers; no live Supabase/Postgres or Groq calls were executed.
- `officer_case_summaries` view was not modified; referral IDs live on `report_analyses`.
- No real support resources or legal texts are seeded in the repository.

## Manual Tasks Owed Before Enabling in Production
1. Apply migrations `008`, `009`, `010`, and `011` to the target Supabase/Postgres database and verify `pg_catalog` / RLS grants.
2. Assign a support-resource curator and import verified Sri Lanka support resources via `scripts/import_support_resources.py`.
3. Assign a qualified legal reviewer, supply/verify exact Sri Lanka legal texts via `scripts/import_legal_corpus.py`, review `si`/`ta` notices, and label `expected_source_ids` in `data/legal/eval/cases.template.json` to run `evaluate_legal_retrieval`.
4. Confirm Groq ZDR, proxy/APM body-logging suppression, and retention policy for `incident_analysis_tool_audit`.
5. Flip `REPORT_ANALYSIS_TOOLS_ENABLED`, `REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`, and `REPORT_TOOL_LEGAL_INFO_ENABLED` to `true` only after steps 1–4 are complete.

## Garbage incident type
`garbage` is best-effort (model judgment plus confidence >= 0.8). Garbage reports skip legal/support tools and referral saving; hotspot and officer-side exclusion is teammate-owned and pending.

## Deterministic lookups
`IncidentAnalysisJob` now runs enabled legal and support lookups in code after the final analysis settles and before referral saving. The lookups are gated by the master tool flag, the per-tool flags (`supports_tool`), and skip `garbage` reports. They use only structured fields (`incident_type`, `red_flags`, `subject`, report language) and never report text. Each lookup has a configurable per-lookup deadline (`REPORT_ANALYSIS_DETERMINISTIC_LOOKUP_TIMEOUT_SECONDS`, default 10 s) and an isolated try/except: a timeout or failure is logged and never fails or drops the completed analysis. The independent legal and support-category lookups run concurrently with `asyncio.gather`, bounded by the overall `REPORT_ANALYSIS_DEADLINE_SECONDS` (default 90 s). Deterministic lookups run after `escalation_decision`, so severity and escalation are unchanged, and they are skipped when the model already called the same tool. Referral resource/source IDs therefore persist even when the model makes no tool calls. New tests cover deterministic referral saving, garbage skip, failure isolation, configured timeout/fallback, concurrent execution, and unchanged escalation (`tests/test_reporting_tools_integration.py`).
