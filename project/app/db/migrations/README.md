# Database migrations

Owner B: future Supabase/Postgres migrations. No migrations or queries run in Phase 1 stubs.

Every future domain table must carry `country` and `region` columns.
Reporter identity belongs only in a separate identity vault, which is not built here.
Never store NIC numbers; verification retains only a verified flag and timestamp.
