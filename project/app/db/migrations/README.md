# Database migrations

## Owner facing mobile Integrity status

Apply `019_report_history_integrity_status.sql` after 018. It updates the
existing owner-scoped history query to return `integrity_status` as
`under_review`, `needs_more_information`, `possible_duplicate`, or null.
Only the neutral status is added; raw flags, duplicate IDs and match text
remain private. An explicit information request or confirmed missing-information
finding takes precedence over duplicate flags. Closed and withdrawn reports
suppress stale notices. Completed checks without a notice return null.

The mobile history detail displays this status after expanding **View details**.
Older responses without the field remain compatible. Run
`tests/report_history_integrity_smoke.sql` in a development database to check
status precedence and owner isolation; the script rolls its fixtures back.

## Editing and removing emergency contacts

Apply `019_manage_emergency_contacts.sql` once, after 006. It adds the owner-checked
update, remove and make-primary functions and lets two contacts swap slots.

## Required time and street-light follow-ups

Apply `010_required_report_context.sql` after the reporting migrations, before
running the updated backend/mobile report flow. It adds a nullable assessment
column to ready preparations, a private `report_context_details` table for
submitted answers, and two backend-only RPC wrappers. Existing report descriptions
are not rewritten. No new AI-generated question text is stored.

Preparation now runs Integrity's Groq context tool on the already processed
source/English text, then atomically stores that assessment with the ready
preparation. The creation wrapper enforces required incident time and conditional
street-light answers in SQL, reusing existing ownership, consent, reference-code
generation and create idempotency. The report and its context details are stored
in the same transaction. Deleting the report cascades to its context row.

The existing period boundaries stay 00:00–04:59 late night, 05:00–11:59 morning,
12:00–16:59 afternoon, 17:00–20:59 evening, and 21:00–23:59 night. Exact incident
time takes priority: street-light details are required from 18:00 inclusive to
06:00 exclusive. Without an exact clock, evening/night/late-night qualify.
Only `working`, `dim`, `off_or_broken`, and `no_streetlights` are valid answers.
If the description already provides the qualifying detail, no question is asked.

After applying 010 and restarting the backend, submit new reports in API mode.
Inspect `reports.time_period`/`incident_clock_time` and
`report_context_details.street_lighting`, `time_source`, `lighting_source`.
`assessment` contains only enum/time metadata, never evidence quotes or narratives.
Groq failures become manual required questions, not guessed values. No Skip or
Don't know choice is offered for these required questions.

`project/tests/report_context_smoke.sql` is a rollback-only SQL test for a
development database after 010. It checks missing-answer rejection, exact-time
priority, atomic answer storage, idempotent replay and deletion cleanup. It is
not executed against Supabase by pytest.

Owner B: Supabase/Postgres migrations. Apply SQL explicitly; the API does not
apply migrations at startup.

Every future domain table must carry `country` and `region` columns.
Reporter identity belongs only in a separate identity vault, which is not built here.

`011_report_history.sql` enables **Account → My reports** in the mobile app.
Apply the complete file in Supabase SQL Editor after the reporting, incident
analysis (`006_incident_analysis.sql`) and integrity (`008`) migrations, then
restart the backend. It adds one read-only service-role RPC; it does not change
or delete existing reports. The authenticated traveller's private ownership hash
is derived on the backend. No caller can select another owner or read the vault.

History includes existing owned reports, newest first, with prepared text,
reference, submission date and a status badge. A `report_cases` row supplies
Escalated for review (`open`), Under review, More information requested,
Confirmed or Dismissed; withdrawal takes precedence. Reports without a case
show Received. This does not confirm delivery to a higher authority. Severity
is read only from completed `report_analyses` rows with low/medium/high values;
unknown or unavailable severity is hidden. No new severity analysis is added.
Analysis/integrity processing states are not displayed. Deleted reports disappear.
Re-run the updated 011 file if already applied: `create or replace` updates the
read-only function without deleting data. Refresh updates the saved states. Raw
input, identity, integrity findings and other reporters' text are not returned.
History is paginated through authenticated `POST /reports/history` (cursor in
the body), marked `no-store`, and its in-memory cache is cleared on sign-out or
account change. Mock mode displays explicitly labelled sample data.

`project/tests/report_history_smoke.sql` is a rollback-only development SQL
test for owner isolation, tied timestamps, pagination, withdrawal, deletion and
function privileges. Run it after 011; pytest does not run SQL smoke scripts.
Never store NIC numbers; verification retains only a verified flag and timestamp.

Apply the numbered migrations in order: 001–003 configure authentication,
004–005 configure reporting, and `006_emergency_contacts.sql` adds private
emergency contacts used by the contact form and SOS calls.

The contact migration was named `004_emergency_contacts.sql` on the feature
branch. If it has already been applied to your database, skip 006: the table
and allocation function are already present. The renumbering changes only
the file order and does not require recreating or deleting existing contacts.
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

Migration 015 (`015_incident_analysis_severity_trace.sql`) adds a private
`severity_review_trace` JSON array to `public.report_analyses` and a completion
RPC wrapper that stores the fixed `critic_unavailable` reason code atomically with
the analysis. Entries contain only the critic/reviser stage and fixed reason code;
they never contain report text. Apply this migration after 006. It has not been
applied or verified against a live database.

## Other migrations and numbering collision

The repository also contains `006_emergency_contacts.sql` and
`007_emergency_location_shares.sql`. The `006` and `007` prefixes therefore do not
identify one globally ordered migration stream. Do not apply files based only on
their numeric prefix or this README; coordinate the intended branch/history and use
the target database's migration ledger.

`007_emergency_location_shares.sql` adds the separate private latest-position
store and the start/read/update/end RPC functions for SMS tracking links.
Only the owner can write or revoke a share; the public read requires the
unguessable token and returns no account identity. The database enforces one
active link per user, a fixed 30-minute expiry, and a 1000-share capacity.
The API does not use process-local share storage and can run multiple workers.

`008_report_integrity_checks.sql` connects new report submissions to the
duplicate/spam worker. Run the complete file in the Supabase SQL Editor after
004/005 (and the other applicable migrations). It creates a backend-only
`report_integrity_checks` table, queue/withdrawal triggers, and claim/finish
functions. It does not delete, rewrite or backfill existing reports. A new
report and its pending check are committed in one transaction.

Restart the backend after applying it. With `REPORT_INTEGRITY_ENABLED=true`
(the default), the backend polls for pending work every five seconds. Submit a
NEW report through the app, then find its `report_id` in
`public.report_integrity_checks` using the Supabase Table Editor. `state`,
`flags`, and `result` show the background findings. A fifth matching submission
within five minutes in the same known grid/district can have
`possible_duplicate`, `possible_spam`, and `similar_report_burst`. These are
metadata flags, not report rejection or deletion. Missing location/history
can produce a partial check; failures are retried up to three total attempts.

Job leases allow multiple API workers and recovery after restart. Withdrawal
cancels work and clears that report's findings; deleting a report cascades to
its check row. The table/functions are service-role-only and are not exposed
to the mobile app or public/authority APIs. No account identity, report text,
precise coordinates, model output or exception diagnostics are stored here.
Existing reports remain unchanged and do not get checks retroactively.

`project/tests/report_integrity_queue_smoke.sql` is a rollback-only SQL smoke
test for a development database after applying 008. It creates fictional reports
and verifies queue creation, lease recovery, stale-token protection, retry
exhaustion, withdrawal cancellation and deletion cleanup. It is not run by pytest.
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

`015_authority_console.sql` is **owner C's draft for B's review**, applied to the shared project for testing. It
was first named 010, then 012; renumbering changed only the file name, so a database that already has
`officer_jurisdictions` must not run it again. It builds the authority
console on the incident-analysis tables from 006/007 instead of keeping a second case store: it adds only
`officer_jurisdictions`, the append-only `authority_actions` log (cascading from `report_cases`) and the SQL
functions the authority API calls, and changes no existing table. Every function checks the officer's
jurisdiction itself: officers read their own regions, or every region of their country read-only, but decide and
see consenting reporters' identity only in their own regions; officer decisions move `report_cases.state`. Clients get no access; `service_role` may only
select and insert log entries, and a trigger refuses edits and any delete other than a cascade. Apply after
004–007. `scripts/test_authority_console.mjs` runs 004–007 and 015 in PGlite, opening cases through the analysis
worker's own functions, to check these rules. See [docs/authority-api.md](../../docs/authority-api.md).

`012_journeys_sharing.sql` (journeys, share links, shared position and route
advice), `013_route_advice_case_record.sql` (the case record kept with advice)
and `014_hotspot_areas.sql` (precomputed hotspot areas) add new tables only and
need no earlier migration beyond 001-005. They were first named 007-009: if the
database already has those tables, skip them. Renumbering changed only the file
names.


Future report-guidance migrations must use migration number 012 or later, preserve
the reporting deletion/privacy rules, and be applied only after review. Similar-case
lookup is a separate teammate change and is not included here.

- 012_garbage_incident_type.sql: adds garbage to the 
eport_analyses.incident_type CHECK constraint. Apply manually; detection is best-effort (model judgment plus confidence threshold).

## Failed-analysis case priority

Apply `016_fail_report_analysis_priority.sql` after `006_incident_analysis.sql`.
It adds `fail_report_analysis_with_priority`; the original function is unchanged.
When an analysis fails after the classifier has already flagged a serious red
flag or rated the report high, the `analysis_failed` officer case now opens at
`high` priority instead of `standard`. Until 016 is applied, the backend falls
back to the original function, so a standard-priority case is still opened.

## Tap details re-run the incident analysis

Apply `017_tap_details_reanalysis.sql` after 016. When a reporter adds tap
details (lighting, crowd, setting, transport) after submitting, a trigger
re-queues the report's analysis (at most twice per report) and the API starts
the re-run straight away; the 15-minute stale sweep catches it otherwise. The
previous result stays in the row while the re-run is pending. If the re-run
fails, `restore_report_analysis` puts it back instead of marking the analysis
failed. A re-run never lowers severity, drops a red flag or closes a case; an
escalating re-run can raise an open standard-priority case to high.
Until 017 is applied there is no re-run: tap details are used only if they
arrive before the first analysis starts, and the extra job the API queues
finds the analysis already completed and does nothing.

## Durable analysis start

Apply `019_durable_report_analysis.sql` after 018. A trigger now creates the
pending `report_analyses` row in the same transaction as the report, the way 008
queues the integrity check. Before 019 the row was created only when the
background job started, so a report whose job was lost (the API stopped between
the 201 response and the job, or the enqueue failed) had no analysis row: the
15-minute stale sweep could not find it, and it was never analysed or sent to an
officer. With 019 the sweep finds such a report once its row is 5 minutes old.
The migration also adds rows for received reports from the last 7 days that
have none, so the sweep analyses them; older reports are left alone.
`start_report_analysis` is unchanged: it already reuses an existing row.
The API also re-queues the job when a create is replayed with the same
Idempotency-Key, so a client retry after an unclear response starts it too.
`project/tests/report_analysis_queue_smoke.sql` is a rollback-only SQL smoke test
for 019.

## Retrying temporary analysis failures

Apply `020_retryable_analysis_failures.sql` after 019. It adds `attempts` and
`retryable` to `report_analyses` and two service-role functions. A failed
analysis still opens its officer case at once (016), at high priority when the
classifier had already flagged danger. When the cause was temporary (a Groq rate
limit or timeout), the worker also calls `mark_report_analysis_retryable`. The
15-minute sweep then re-runs such failures at least 5 minutes after they failed,
at most twice per report, through `retry_report_analysis`: the row goes back to
pending with a new generation token, so a late result from the failed run cannot
be saved. A retry that succeeds completes the analysis as usual; the officer
case stays open, now with the analysis, and can still be raised to high (017).
Withdrawn reports are never retried. Until 020 is applied the backend skips the
marking and the retry pass, and failures stay final as before.
`project/tests/report_analysis_retry_smoke.sql` is a rollback-only SQL smoke test
for 020.

## Per-user report limits

Apply `021_report_rate_limits.sql` after 020. It adds `report_rate_limits` and
`consume_report_attempt`, the same rolling-window pattern as the signup limit
(001). The API calls it before every report preparation and creation, keyed by
the report owner hash (never the user id). Defaults: 20 preparations an hour and
60 a day (preparation runs again on every visit to the review screen), 10 reports
an hour and 30 a day; set them with `REPORT_PREPARE_LIMIT_PER_HOUR`,
`REPORT_PREPARE_LIMIT_PER_DAY`, `REPORT_CREATE_LIMIT_PER_HOUR` and
`REPORT_CREATE_LIMIT_PER_DAY`. Over the limit the API returns 429 `RATE_LIMITED`
with `Retry-After: 3600`, before any model call or write. A create retried with an
Idempotency-Key the same user already used is not counted. If the limiter fails,
or 021 is not applied yet, the request goes ahead and a warning is logged: a
limiter fault never blocks a safety report.
`project/tests/report_rate_limits_smoke.sql` is a rollback-only SQL smoke test
for 021.

## Follow-up questions

Apply `022_followup_questions.sql` after 021. The follow-up tables and
`add_report_addition` already existed (004/005); 022 adds the English copy of the
questions (`report_followups.questions_en`), `issue_report_followups`, and lets
`followup_answers` re-queue the analysis through the 017 trigger (shared cap of
two re-runs per report). After a report's analysis completes with missing
details, the worker issues round 1 once: up to three multiple-choice questions,
written by the model and checked in code, or fixed, reviewed questions when that
fails (`app/agents/incident_analysis/followup_questions.py`). The model writes them
only in the languages in `REPORT_FOLLOWUPS_MODEL_LANGUAGES` (default `en`); Sinhala
and Tamil reports get the fixed questions until the model's wording is reviewed.
The reporter reads them with `GET /reports/{id}/followups` and answers or skips
with `POST /reports/{id}/followups/answers` (choices only, no free text). Answers
re-run the analysis, which reads them through the English copy; a skip only closes
the questions. Withdrawal empties both copies of the questions. Until 022 is
applied the worker logs `followup_questions_unavailable` and issues nothing.
`project/tests/report_followups_smoke.sql` is a rollback-only SQL smoke test for 022.

## Stored report agent traces

Apply `023_report_agent_trace.sql` after 022. It adds `report_analyses.agent_trace`
and the service-role function `record_report_agent_trace`. After the report graph
saves an analysis, the pipeline stores that run's handoffs on the same row: each
Incident Analysis and Integrity message in order (severity, type, missing details,
Integrity's verdict and reason codes, latency), then the revision count, the
decision, the officer-case priority and reason
(`app/shared/schemas/report_agent_trace.py`). The function accepts only fixed codes,
numbers and booleans: every string must be one word of letters, digits and
underscores, so no report text, summary or identity can be stored. It writes only
for the analysis generation that is still current and only while the report is
received. A new generation (tap details, follow-up answers, retry) and a withdrawal
clear the trace; deleting the report deletes it with the analysis row (006
cascade). Clients and the officer console cannot read it (006 revokes the table
from `anon` and `authenticated`; the console RPCs name their columns).
`scripts/show_trace.py report` prints it. Until 023 is applied the pipeline logs
`report_graph_trace_not_recorded` and the backend log is the only record of the
handoffs. `project/tests/report_agent_trace_smoke.sql` is a rollback-only SQL smoke
test for 023.

## Recurring incident cases

Apply `025_recurring_incidents.sql` after 024. It adds service-only area/type
pattern cases, linked reports, a durable scope queue and officer review actions.
Defaults are three candidate events across two dates within 30 days. Same-date,
same-period reports are conservatively bucketed as one event until officer review.
Public warnings require current eligibility and explicit officer confirmation;
changes suppress stale warnings. No reports are merged, no identities are linked,
and individual urgent escalation remains independent. See
[recurring incidents](../../../docs/recurring-incidents.md) for rollout, policy,
API and isolated PostgreSQL verification instructions.
