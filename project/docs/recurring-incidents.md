# Recurring incident review

This feature groups **area and incident-type patterns**, not alleged offender
identities. It opens one SafeStep officer review case with links to the original
reports. It does not create an official police investigation or merge reports.

## Enable

1. Apply `app/db/migrations/025_recurring_incidents.sql` after migration 024 using
   the same controlled migration process as the other reporting migrations.
   The application does not apply migrations. The migration queues existing
   coarse-location report scopes for evaluation; it does not reclassify reports.
2. Set `REPORT_RECURRENCE_ENABLED=true` and restart FastAPI. It defaults to false
   so installing code before migration 025 does not start an unavailable worker.
3. Open `/console/patterns` in API mode with an officer account with jurisdiction.
4. The mobile safety map displays confirmed area warnings in API mode. It polls
   every 30 seconds while the screen is active. No push notifications are sent.

## Policy

`incident_pattern_policy` is a service-only, singleton configuration table:

| Field | Default | Meaning |
| --- | --- | --- |
| `window_days` | 30 | Inclusive rolling incident-date window, ending today |
| `minimum_events` | 3 | Minimum distinct candidate event buckets |
| `minimum_dates` | 2 | Minimum different incident dates |
| `timezone` | Asia/Colombo | Date boundary for this Sri Lanka deployment |
| `version` | recurrence-v1 | Record alongside reviewed evidence |

These are initial heuristics, not validated probabilities. Change the version
when changing policy. Updating policy queues all patterns and suppresses public
warnings until recomputation. Evaluate 3/14 days and 5/30 days against 3/30 days
using independent labels before claiming one threshold is best.

Automatic grouping requires the same country, region, existing approximately
1 km privacy cell, and specific incident type. `other`, `unknown`, `garbage`,
district-only locations, unknown dates, future dates and expired incidents do
not count. A cell is not a named bus stop. Adjacent cells are not automatically
combined. No new exact coordinates, names or owner identifiers are collected.

Only active reports with completed analysis and completed, unflagged Integrity
checks count. An existing individual officer case must be confirmed. Pattern
confirmation never clears an individual anomaly flag or confirms another case.

## Candidate events, witnesses and uncertainty

The incident classifier assigns a type to each report separately. For example,
reports about obscene remarks and unwanted sexual comments can both receive
`verbal_harassment`. The recurrence worker groups that stored type within the
same privacy cell, country and region. Jaccard word overlap belongs to the
Integrity duplicate check. A `possible_duplicate` flag excludes the report
from the recurrence count.

The first version conservatively counts reports on the same incident date and
broad period as one candidate event. If an eligible report has unknown period,
automatic buckets for that entire date collapse to one. This can undercount
distinct events; it avoids presenting multiple witnesses as separate incidents.
This is not semantic event resolution, and neither report count nor event count
establishes how many independent people submitted reports.

Officers can explicitly split a report into a separate candidate event or group
reports from the same date as the same event. They can exclude/restore membership
without changing the original report. Restoration does not bypass eligibility.
Manual grouping does not link reports across incident dates. Each action requires
a reason and the current evidence signature. Phone/email/NIC patterns in reasons
are masked by the existing authority service; officers must omit names, private
addresses and other identifying details. Sinhala and Tamil UI additions need
fluent-speaker review before public deployment.

## Persistence and concurrency

Tables: `incident_patterns`, `incident_pattern_reports`, `incident_pattern_cases`,
`incident_pattern_actions`, `incident_pattern_jobs`, `incident_pattern_policy`.
All have RLS enabled with privileges limited to `service_role`; browser sessions
cannot access the tables or functions directly. HTTP officer routes verify role,
and every SQL officer function checks the officer's jurisdiction.

Triggers on reports, analyses, Integrity results and individual officer cases
enqueue a scope in the same transaction as changes. The worker reconciles a scope
in a single database transaction using `FOR UPDATE SKIP LOCKED` and a scope advisory
lock. A crash rolls back; there is no detached job completion that can overwrite
a newer generation. Unique keys prevent duplicate pattern cases and duplicate
action records. Five failed attempts mark a job failed; fixed-code worker warnings
signal failures without logging report content. Inspect/requeue failed jobs through
service-only administration after fixing the cause. New scope changes reset retry
attempts. A five-minute sweep handles date-window expiry, including quiet areas.

Signatures bind eligible report IDs, current analysis generations, event buckets
and thresholds. New/removed eligible evidence resets the case to awaiting review.
Actions retain the reviewed signature, policy version and event count. Keys replay
the same action; changed payloads with the same key conflict. Original reports and
individual urgent escalation are not rewritten or replaced by recurrence processing.

## Officer and public APIs

- `GET /authority/patterns?limit=50&cursor=...`: jurisdiction-only grouped cases,
  keyset pagination; response has `items` and `next_cursor`.
- `GET /authority/patterns/{pattern_id}?limit=50&cursor=...`: live, processed timeline
  with `reports_next_cursor` and the latest 100 review actions. Timeline paging
  does not truncate the database's event count.
- `POST /authority/patterns/{pattern_id}/actions`: `Idempotency-Key` UUID required.
  Body: `action`, `reason`, `signature`; membership actions also take `report_id`,
  and `same_event` takes `target_report_id`. Supported actions are confirm, dismiss,
  request_info, close, reopen, exclude_report, restore_report, same_event,
  separate_event and raise_priority. `request_info` marks the review state; it does
  not automatically send questions to reporters. Stale signatures return 409.
- `GET /recurring-incidents?country=lk&region=...`: at most 100 most recently updated
  officer-confirmed, qualifying patterns. Public fields are ID, country, region,
  grid cell, coarse cell centre, incident type and window days. No report references,
  exact dates, counts, summaries, identities or officer actions are returned.

All responses are `no-store`. Public output requires today's evaluation, an
unchanged confirmation signature and no pending/failed scope job. Withdrawal,
deletion, reanalysis and pending Integrity work therefore suppress warnings before
the worker runs. Daily expiry also suppresses them until recomputed. Mobile
revalidation is periodic, so an already displayed warning can remain until the next
successful refresh (up to the polling interval while active). Failed revalidation
hides existing warnings. Offline/background operation cannot guarantee freshness.

The public warning is separate from hotspot eligibility and does not introduce a
spam/anomaly flag. The existing hotspot filters and urgent escalation remain in
force. The warning describes reviewed reports, never guaranteed current danger or
safety. Officer identity access stays in the existing per-report case API, under
current consent; this feature exposes no reporter identity.

## Check the feature in a test project

1. Enable the worker as described above. Choose a map pin in the test officer's
   jurisdiction, preferably in a cell with no earlier reports.
2. Submit three fictional reports of separate incidents of the same type at that
   pin on three recent evenings. In **When & where**, expand **Add exact date or
   time (optional)**, enter each incident's date as `YYYY-MM-DD`, and check it on
   the review screen. Submitting all three today is fine. The rule uses the
   incident dates.
3. After analysis and Integrity checks finish, open **Recurring incidents** at
   `/console/patterns`. With three eligible reports in a fresh cell, expect one
   case awaiting review with three events across three dates.
4. Select **Confirm pattern for area warning**, enter a reason, and record the
   action. Open the mobile **Safety Map** in API mode and allow one 30-second
   refresh interval for the warning to appear.

If the case is missing, check the saved incident dates first. Three reports for
the same night can contribute at most one automatic event. A pattern can also
have linked reports and zero eligible events. Check for incomplete Integrity
checks, flags and open individual cases before comparing the counts with the
threshold. A grouped case first appears in the officer queue when it qualifies.

## Verify without a live database

From the repository root:

```powershell
npm.cmd install --prefix .tmp-recurrence --no-save --package-lock=false @electric-sql/pglite@0.6.1
node project/scripts/test_recurring_incidents.mjs .tmp-recurrence/node_modules/@electric-sql/pglite/dist/index.js
cd project
.\.venv\Scripts\python.exe -m pytest tests/test_recurring_incidents.py tests/test_authority_api.py tests/test_health.py -q
```

The JavaScript script runs the unmodified migration against an in-memory real
PostgreSQL WASM engine with a minimal prerequisite schema and the existing authority
helper functions. It never reads `.env` or connects to Supabase. It tests SQL policy,
counting, confirmation, exclusions, event grouping, stale evidence, role privileges,
replays, withdrawal and deletion. API tests use mocked persistence. Deployment
should additionally exercise migration 025 against a staging database with the full
preceding migrations; the in-memory harness is not a multi-process load test.
