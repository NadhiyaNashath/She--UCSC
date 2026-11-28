# Database migrations

Owner B: Supabase/Postgres migrations. Apply SQL explicitly; the API does not
apply migrations at startup. Verify the target database's migration ledger before
running any file; this repository cannot prove which migrations a deployment has
applied.

## Reporting and analysis

The reporting schema/functions are in:

- `004_reporting_tables.sql`
- `005_reporting_functions.sql`
- `006_incident_analysis.sql`
- `007_case_reason_reviewer_disagreement.sql`
- `008_incident_analysis_tool_audit.sql`
- `009_support_resources.sql`
- `010_legal_info_corpus.sql`
- `011_analysis_referrals.sql`

The user has reported that the incident-analysis migration 006 and reviewer-reason
migration 007 were applied. This is not an independent live-database verification.
Migration 006 creates `report_analyses` and `report_cases`; both cascade on report
deletion. Migration 007 allows the `reviewer_disagreement` case reason. Reporting
also has a private ownership link and restricted current-consent identity vault;
these are not unbuilt placeholders.

Migration 008 adds only `incident_analysis_tool_audit`: random per-call references,
fixed tool names/status/result-summary codes, validated structured arguments and
latency. It has no report/user foreign key or report-derived correlation key.
RLS is enabled; only `service_role` receives insert/select, with no application
update/delete/truncate grant. The application writes a started row before executing
a tool and a terminal row afterward. A privileged retention/purge period is not
configured or approved. The registered `lookup_support_resources` tool is behind
default-off flags, and the migration's deployment state is not verified.

Migration 009 adds curated `support_resources` reference rows only; it contains no
report-derived data or report/user foreign key. RLS and table grants allow the
service role to SELECT only. Import through the generated SQL from
`scripts/import_support_resources.py` using an authorized migration-owner role, not
the application service role. No real rows are seeded; see
`docs/support-resources-verification.md` for the verification gate and owner status.

Migration 010 adds `legal_sources` and `legal_source_chunks`, with source/version
metadata and exact section passages. Chunk rows snapshot source title, citation,
URL, language, version and verification date; source deletion cascades to its
chunks. GIN indexes cover the structured retrieval tags. These tables contain no
report-derived data and have no report/user FK. RLS and grants allow the service
role to SELECT only. `scripts/import_legal_corpus.py` emits SQL from supplied source
files and never connects to a database. No law text is seeded; qualified legal
review and migration application remain unverified. See `docs/legal-corpus.md`.

Migration 011 (`011_analysis_referrals.sql`) adds `referral_categories`,
`referral_resource_ids`, and `legal_source_ids` columns to `public.report_analyses`
plus the `save_report_analysis_references` RPC. It stores verified IDs and category
enums only (no identity or report text) and preserves `report_analyses` cascade
deletion on report removal. Deployment application is unverified.

## Other migrations and numbering collision

The repository also contains `006_emergency_contacts.sql` and
`007_emergency_location_shares.sql`. The `006` and `007` prefixes therefore do not
identify one globally ordered migration stream. Do not apply files based only on
their numeric prefix or this README; coordinate the intended branch/history and use
the target database's migration ledger.

`007_emergency_location_shares.sql` defines the separate private latest-position
store and start/read/update/end RPC functions for SMS tracking links. Only the owner
can write or revoke a share; the public read requires the unguessable token and
returns no account identity. The database enforces one active link per user, a
fixed 30-minute expiry, and a 1000-share capacity. The API does not use
process-local share storage and can run multiple workers.

Expired links are immediately unreadable through the public RPC. Starting a share
deletes expired rows. For physical retention when there are no new starts, schedule
this maintenance query in Supabase (for example every minute):

```sql
delete from public.emergency_location_shares where expires_at <= now();
```

This query needs a privileged database maintenance role; no public cleanup or
table-write permission is granted. No location history or SMS delivery status is
stored, and precise SOS positions are never joined to reports or hotspots.

Future report-guidance migrations must use migration number 012 or later, preserve
the reporting deletion/privacy rules, and be applied only after review. Similar-case
lookup is a separate teammate change and is not included here.
