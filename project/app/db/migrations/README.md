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
