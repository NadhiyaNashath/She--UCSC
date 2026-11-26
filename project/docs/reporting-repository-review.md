# R1: applied reporting SQL review

Read-only review of checked-in `004_reporting_tables.sql` and `005_reporting_functions.sql`. Neither migration was executed or modified. Deployment and rollback self-test results are owner-reported, not independently verified here.

## Exact public RPC interface

All arguments below are named arguments. Unless marked `DEFAULT`, every argument is required, including nullable arguments (send JSON null). All eight functions return JSONB, use security invoker, pin an empty search path, revoke execution from PUBLIC/anon/authenticated and grant it to service_role.

| Function | Arguments in declaration order | Returned JSON keys |
| --- | --- | --- |
| accept_prepare_operation | p_owner_hash text; p_country text; p_region text; p_draft_id uuid; p_operation_id uuid; p_source_revision integer; p_lease_seconds integer DEFAULT 60 | state, generation, lease_token, replayed; result_id additionally on replay (nullable) |
| publish_report_preparation | p_owner_hash text; p_country text; p_region text; p_draft_id uuid; p_operation_id uuid; p_generation bigint; p_lease_token uuid; p_source_revision integer; p_input_method text; p_redacted_source text; p_english_text text; p_language text; p_language_source text; p_translation_status text; p_location_kind text; p_district_id text; p_grid_id text; p_centroid_latitude double precision; p_centroid_longitude double precision; p_resolution_m integer; p_ttl_seconds integer DEFAULT 86400 | preparation_id, expires_at |
| create_report_from_preparation | p_owner_hash text; p_country text; p_region text; p_preparation_id uuid; p_idempotency_key uuid; p_payload_digest text; p_source_revision integer; p_subject text; p_time_period text; p_incident_date date; p_incident_clock_time time; p_incident_timezone text; p_share_identity boolean; p_notice_version text; p_notice_locale text; p_user_id uuid; p_reference_code text | report_id, reference_code, created |
| update_report_consent | p_owner_hash text; p_country text; p_region text; p_report_id uuid; p_idempotency_key uuid; p_payload_digest text; p_share_identity boolean; p_notice_version text; p_notice_locale text; p_user_id uuid | consent_id, replayed |
| add_report_addition | p_owner_hash text; p_country text; p_region text; p_report_id uuid; p_idempotency_key uuid; p_payload_digest text; p_kind text; p_question_set_id uuid; p_payload jsonb | addition_id, created |
| withdraw_report | p_owner_hash text; p_country text; p_region text; p_report_id uuid; p_idempotency_key uuid; p_payload_digest text; p_notice_version text; p_notice_locale text | withdrawn, replayed |
| delete_report | p_owner_hash text; p_country text; p_region text; p_report_id uuid; p_idempotency_key uuid; p_payload_digest text | deleted, replayed |
| purge_expired_report_data | p_batch integer DEFAULT 1000 | preparations, draft_state, idempotency, claims, tombstones, outbox |

Results are internal acknowledgements, not API receipts. Read current rows and reauthorize before returning content; do not cache serialized report/identity responses as idempotency outcomes.

## Fixed exceptions

| Fixed message | Function(s) explicitly raising it |
| --- | --- |
| operation_conflict | accept_prepare_operation |
| draft_already_submitted | accept_prepare_operation |
| revision_regressed | accept_prepare_operation |
| operation_superseded | publish_report_preparation |
| lease_expired | publish_report_preparation |
| invalid_ttl | publish_report_preparation |
| identity_user_required | create_report_from_preparation, update_report_consent |
| preparation_used | create_report_from_preparation |
| preparation_not_found | create_report_from_preparation |
| preparation_stale | create_report_from_preparation |
| preparation_expired | create_report_from_preparation |
| report_not_found | create_report_from_preparation, update_report_consent, add_report_addition, withdraw_report, delete_report |
| report_withdrawn | update_report_consent, add_report_addition |
| question_set_not_found | add_report_addition |
| question_set_closed | add_report_addition |
| question_set_mismatch | add_report_addition |
| idempotency_conflict | report_idem_lookup, transitively called by create/consent/addition/withdraw/delete |

004 trigger helpers additionally raise append_only, report_immutable and withdrawal_final. PostgreSQL constraints/casts/privileges may raise other errors. Unknown errors must become a fixed repository_unavailable error; never forward SQL details, messages, constraint data, response bodies or tracebacks. A reference-code collision alone is recognized from SQLSTATE 23505 and the exact reports_reference_code_key constraint, and retried once with a newly generated code.

## Source-of-truth resolutions (Step A)

The deployed 004/005 SQL is the source of truth for these five formerly divergent contract/schema items. No 006 draft is needed: each is an application/document alignment, not a database defect.

| Item | Resolution | Files changed |
| --- | --- | --- |
| Preparation TTL | Send 005's 86400-second default explicitly. Prepared content lives for 24 hours unless a later migration changes the database default. | repository.py, reporting-contract.md, reporting-tables.md, test_reporting_repository.py |
| Follow-up answer payload | Stored followup_answers JSON is `{round, answers}`; p_question_set_id is supplied separately after the repository resolves the current issued set by report and round. Stored skips remain `{round, question_set_id}`. | reporting.py, repository.py, reporting-contract.md, reporting-tables.md, tests |
| JSON payload limits | The strict schemas serialize safe JSON and reject values over PostgreSQL's 8192-byte limit, including Unicode UTF-8 bytes. | reporting.py, reporting-contract.md, reporting-tables.md, tests |
| Timezone length | ReportTime now has SQL's 1–64-character cap, in addition to IANA syntax/config membership. | reporting.py, reporting-contract.md, reporting-tables.md, tests |
| not_required semantics | SQL permits identical redacted/English text for any stored language. Schemas/documentation now match; callers still choose this state only when translation was deliberately skipped. | reporting.py, reporting-contract.md, reporting-tables.md, tests |

SQL JSON checks still do not recursively enforce answer schemas, tap enums, question/option membership, question safety or uniqueness. SQL whitespace trimming is less strict than Python strip. SQL does not certify redaction or correct coarsening.
- Draft scope uniqueness is global per owner/draft, but accept selects state by scope after ON CONFLICT: reusing a draft across scopes can reach a non-fixed database error. Existing-operation replay does not check source revision, lease expiry, current generation or submitted draft state. No lease recovery RPC is supplied. Concurrent mutation retries may race on the idempotency unique constraint; repository does not retry uncertain writes.
- Some mutation replay lookups precede report locking/lifecycle checks. Callers must reauthorize current owner/resource state before returning content, and must not treat old acknowledgements as current receipts.
- Withdraw records a withdrawal decision only on the first transition; tables design says each accepted new consent operation records an event. Withdrawal is not itself a consent update. No change made.
- Outbox insertion alone does not implement synchronous aggregate invalidation/suppression, hotspot membership removal, analysis cancellation or outbox delivery. The eligible-report view checks lifecycle/location, but not analysis/integrity/jurisdiction gates.
- Delete covers the new reporting FK children and draft/operation/idempotency artifacts. It does not explicitly purge report_analysis, cases, agent_traces, embedded JSON, caches or downstream memberships. Actual external FKs remain unverified. The seven-day draft/preparation tombstone differs from the documents' proposed bounded 24-hour retry window; delete-operation idempotency is still 24 hours.
- Purge has no SQL bounds on p_batch and can remove expired claims/draft state without checking active execution leases. Repository bounds batch size; scheduling and safe lease coordination are future work.
- The contract requires immediate ingress coarsening before downstream processing; the latest route outline lists coarsening after translation. Resolve before R2; R1 accepts only already-coarsened locations.
- Reporting error messages from SQL are not automatically public contract error keys. R1 uses internal typed errors; future routes must deliberately map them to the existing response envelope.

## Application responsibilities and release gates

- Derive owner_hash with HMAC-SHA256 over the authenticated canonical lowercase hyphenated UUID using REPORT_OWNER_PEPPER. Keep it private and separate from NIC pepper; use compare_digest for Python comparisons.
- Compute SHA-256 over canonical safe/redacted JSON only: sorted keys, compact separators, UTF-8, no NaN. Never fingerprint raw requests/text/coordinates. Explicitly construct safe operation payloads; exclude generated reference codes and auth user IDs from the digest.
- Require traveller auth at ingress; obtain identity UUID only from that verified subject and pass it only for explicit share_identity consent. A report row never receives that UUID. Hide not-owned resources as report_not_found.
- Validate country/region/district, timezones, published notice version/locale, tap enums, follow-up question/option membership, limits and safe text. Country config currently supplies districts but no region/timezone/consent-version registries. R1 takes explicit server-side policy allowlists, failing closed on missing membership. Config population is required before wiring routes.
- Generate reference codes server-side and retry only the exact reference-code unique constraint once. Preserve UUID idempotency keys and replay flags. Never retry network/unknown transaction failures blindly.
- Prepare services must enforce redaction/name-address fail-closed/classification/translation limits, lease and generation, immediate coarsening, request deadline and configured rate limits. R1 does not prove text was redacted merely because a PreparedText model is valid.
- Read current data through private owner_hash checks; reconstruct nested time/location/consent API shapes from flat storage columns. Never expose private RPC acknowledgements or owner hashes directly as API responses.
- B/C must cover persisted CaseRecord.report.redacted_text, incident_analysis/integrity sections and trace copies. app/agents/orchestrator/trace.py stores message.content.model_dump_json() in result trace content; graphs.py clones whole CaseRecords. These are currently scaffold/in-memory interfaces, not evidence of deployed storage cleanup. Inventory report_analysis/cases/agent_traces/audit/caches/queues and external FKs before enabling delete.

No migration, route, frontend, provider call, cleanup schedule or live database check is part of R1.
