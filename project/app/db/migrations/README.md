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

Expired links are immediately unreadable through the public RPC. Starting a
share deletes expired rows. For physical retention when there are no new starts,
schedule this maintenance query in Supabase (for example every minute):

```sql
delete from public.emergency_location_shares where expires_at <= now();
```

This query needs a privileged database maintenance role; no public cleanup or
table-write permission is granted. No location history or SMS delivery status is
stored, and precise SOS positions are never joined to reports or hotspots.

`010_authority_console.sql` is **owner C's draft for B's review**, not yet applied. It builds the authority
console on the incident-analysis tables from 006/007 instead of keeping a second case store: it adds only
`officer_jurisdictions`, the append-only `authority_actions` log (cascading from `report_cases`) and the SQL
functions the authority API calls, and changes no existing table. Every function checks the officer's
jurisdiction itself: officers read their own regions, or every region of their country read-only, but decide and
see consenting reporters' identity only in their own regions; officer decisions move `report_cases.state`. Clients get no access; `service_role` may only
select and insert log entries, and a trigger refuses edits and any delete other than a cascade. Apply after
004–007. `scripts/test_authority_console.mjs` runs 004–007 and 010 in PGlite, opening cases through the analysis
worker's own functions, to check these rules. See [docs/authority-api.md](../../docs/authority-api.md).
