# Report-derived content purge inventory

Step C review of checked-in application code and applied migrations 004/005/006/007. This is a deletion-plan inventory, not a claim that a production environment has no other storage. Database owners must inventory live schema, functions, views, workers, observability systems, backups and external services before enabling deletion.

## Confirmed reporting database records outside `public.reports`

`delete_report` removes the report row and therefore cascades to `report_owners`, `report_consents`, `reporter_identities`, `report_followups`, `report_additions` and `report_submission_bindings`. It explicitly removes matching draft state, operation claims and idempotency rows, and leaves a bounded deletion tombstone with opaque owner/draft/preparation IDs only. It emits one reference-only `report_outbox` event for map/district aggregate invalidation. A purge for a report must ensure the outbox consumer has invalidated and suppressed derived output before any cached result can be served.

`report_preparations` are redacted-only and are removed by consumption, supersession, expiry cleanup or cascading draft-state deletion. They must be included in a report/draft purge even when no `reports` row exists yet.

Migration 006 adds `report_analyses` and `report_cases`, both scoped to and foreign-keyed by `(report_id,country,region)` with `ON DELETE CASCADE`. Migration 007 adds `reviewer_disagreement` to the allowed `report_cases.reason` values; the reviewer flow now records that reason directly. Deleting a report removes its analysis output and associated case rows. The analysis job reads report fields through the service-role client and holds them only in worker memory while classifying and reviewing; its BackgroundTasks payload contains only report ID, country and region. No analysis text is copied to a durable queue, trace or log by this implementation.

## Application inventory

| Location | Current persistence status | Report-derived content | Required purge action before production |
| --- | --- | --- | --- |
| `app/shared/schemas/case_record.py` | No database/file persistence found | `ReportRecord.redacted_text`; agent output sections | If a CaseRecord is ever persisted, key it by report ID and hard-delete it and any snapshots during delete. Do not persist raw text, identity links or owner hashes. |
| `app/agents/orchestrator/trace.py` | In-memory model only; no database/file writer found | `TraceEntry.content` receives serialized typed agent output | Replace content-bearing traces with reference-only/fixed-code traces before reporting is enabled. Purge every trace row/object keyed by report ID. |
| `app/agents/orchestrator/graphs.py` | In-memory workflow state only | Cloned CaseRecord objects during execution | Cancel/guard workers on deletion and prevent late publication. No durable cleanup target is implemented. |
| `app/core/db.py` `enqueue_job` | FastAPI BackgroundTasks only; no durable queue | `JobPayload` contains report ID, country and region only; report content exists temporarily in worker memory | A future queue/outbox must retain only opaque IDs/scope and delete/cancel report jobs by report ID and generation token. |
| `app/modules/authority` with draft migration 015 | Append-only `authority_actions` (officer decisions on `report_cases`); no copy of case content | Officer reasons (masked for phone/email/ID), acting officer's email, decision | Covered: `authority_actions.case_id` references `report_cases (id)` with `on delete cascade`, and `report_cases` cascades from `reports`, so `delete_report` removes both. Withdrawal hides them from officer views. Whether to keep a content-free log tombstone is open ([authority-api.md](authority-api.md)). |
| `report_analyses`, `report_cases` | Added by migration 006; both cascade on report deletion. Migration 007 permits `reviewer_disagreement` case reasons. | Analysis fields and summary; case classification and escalation fields | Confirm migrations 006/007 are applied; verify cascade behavior in the target environment and include any future non-cascading copies. |
| `app/agents/incident_analysis/job.py` and `app/modules/reports/cleanup.py` | In-memory worker and startup/15-minute stale-pending sweep | Report text is held only during a job; logs contain fixed event/code, report ID and latency | A worker already running at deletion may finish late; migration generation/lifecycle checks must reject withdrawn or superseded completion. Confirm no platform-level task capture or content-bearing exception logging is enabled. |
| `agent_traces`, audit tables, caches, search/vector stores, blob stores | No additional writers found in checked-in Python or migrations 004/005/006/007 | Unverified outside the in-memory workflow | Inventory each live object and enforce delete-by-report-ID, including embedded JSON, materialized views, indexes, cache keys and replicas. |
| Observability, reverse proxies, APM, backups | Outside repository | Unverified | Confirm body/query/header suppression, retention and deletion policy separately. Application deletion cannot erase provider or backup retention by itself. |

No checked-in durable queue or separate agent-trace writer exists. Migration 006 defines `report_analyses` and `report_cases`; migration 007 adds the reviewer-disagreement case reason. Their database rows cascade on report deletion. This is not proof that production infrastructure has no external copies.

## Required purge sequence

1. Authorize the owner through `report_owners`; never use reporter identity or NIC registry.
2. Prevent/cancel late analysis/follow-up work with report lifecycle and generation checks.
3. In the same reviewed transaction, remove live report records and create only the bounded opaque deletion tombstone/outbox invalidation required by 005.
4. Delete every external CaseRecord, analysis, trace, case, vector/search, cache and job record keyed by the report; invalidate aggregate/map/route output and hide it until recomputed.
5. Verify no worker can recreate content after deletion. Handle backups, replicas, provider retention and monitoring retention under their separately approved policies.
