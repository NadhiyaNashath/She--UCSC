# Report-derived content purge inventory

Step A review of checked-in application code and applied migrations 004/005. This is a deletion-plan inventory, not a claim that a production environment has no other storage. Database owners must inventory live schema, functions, views, workers, observability systems, backups and external services before enabling deletion.

## Confirmed reporting database records outside `public.reports`

`delete_report` removes the report row and therefore cascades to `report_owners`, `report_consents`, `reporter_identities`, `report_followups`, `report_additions` and `report_submission_bindings`. It explicitly removes matching draft state, operation claims and idempotency rows, and leaves a bounded deletion tombstone with opaque owner/draft/preparation IDs only. It emits one reference-only `report_outbox` event for map/district aggregate invalidation. A purge for a report must ensure the outbox consumer has invalidated and suppressed derived output before any cached result can be served.

`report_preparations` are redacted-only and are removed by consumption, supersession, expiry cleanup or cascading draft-state deletion. They must be included in a report/draft purge even when no `reports` row exists yet.

## Application inventory

| Location | Current persistence status | Report-derived content | Required purge action before production |
| --- | --- | --- | --- |
| `app/shared/schemas/case_record.py` | No database/file persistence found | `ReportRecord.redacted_text`; agent output sections | If a CaseRecord is ever persisted, key it by report ID and hard-delete it and any snapshots during delete. Do not persist raw text, identity links or owner hashes. |
| `app/agents/orchestrator/trace.py` | In-memory model only; no database/file writer found | `TraceEntry.content` receives serialized typed agent output | Replace content-bearing traces with reference-only/fixed-code traces before reporting is enabled. Purge every trace row/object keyed by report ID. |
| `app/agents/orchestrator/graphs.py` | In-memory workflow state only | Cloned CaseRecord objects during execution | Cancel/guard workers on deletion and prevent late publication. No durable cleanup target is implemented. |
| `app/core/db.py` `enqueue_job` | FastAPI BackgroundTasks only; no durable queue | `JobPayload` currently contains country, region and record ID, not narrative content | A future queue/outbox must retain only opaque IDs/scope and delete/cancel report jobs by report ID and generation token. |
| `app/modules/authority` | Stub response code only; no report/case persistence found | None found | Before real cases exist, add FK/reference-only deletion coverage for case records and authority action copies. |
| `report_analysis`, `cases`, `agent_traces`, audit tables, caches, search/vector stores, blob stores | No tables/writers found in 004/005 or checked-in Python | Unverified | B/C must inventory each live object and enforce delete-by-report-ID, including embedded JSON, materialized views, indexes, cache keys and replicas. |
| Observability, reverse proxies, APM, backups | Outside repository | Unverified | Confirm body/query/header suppression, retention and deletion policy separately. Application deletion cannot erase provider or backup retention by itself. |

No current checked-in cache, durable queue, `report_analysis`, `cases` or `agent_traces` table exists. That is absence of implementation evidence, not proof of absence in Supabase or deployment infrastructure.

## Required purge sequence

1. Authorize the owner through `report_owners`; never use reporter identity or NIC registry.
2. Prevent/cancel late analysis/follow-up work with report lifecycle and generation checks.
3. In the same reviewed transaction, remove live report records and create only the bounded opaque deletion tombstone/outbox invalidation required by 005.
4. Delete every external CaseRecord, analysis, trace, case, vector/search, cache and job record keyed by the report; invalidate aggregate/map/route output and hide it until recomputed.
5. Verify no worker can recreate content after deletion. Handle backups, replicas, provider retention and monitoring retention under their separately approved policies.
