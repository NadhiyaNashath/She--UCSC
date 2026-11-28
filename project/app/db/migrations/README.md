# Database migrations

Owner B: Supabase/Postgres migrations. Apply SQL explicitly; the API does not
apply migrations at startup.

Every future domain table must carry `country` and `region` columns.
Reporter identity belongs only in a separate identity vault, which is not built here.
Never store NIC numbers; verification retains only a verified flag and timestamp.

Apply the numbered migrations in order: 001–003 configure authentication,
004–005 configure reporting, and `006_emergency_contacts.sql` adds private
emergency contacts used by the contact form and SOS calls.

The contact migration was named `004_emergency_contacts.sql` on the feature
branch. If it has already been applied to your database, skip 006: the table
and allocation function are already present. The renumbering changes only
the file order and does not require recreating or deleting existing contacts.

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

Expired links are immediately unreadable through the public RPC. Starting a
share deletes expired rows. For physical retention when there are no new starts,
schedule this maintenance query in Supabase (for example every minute):

```sql
delete from public.emergency_location_shares where expires_at <= now();
```

This query needs a privileged database maintenance role; no public cleanup or
table-write permission is granted. No location history or SMS delivery status is
stored, and precise SOS positions are never joined to reports or hotspots.
