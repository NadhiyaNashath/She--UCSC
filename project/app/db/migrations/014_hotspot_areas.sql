-- Owner A: precomputed hotspot areas (architecture: "DBSCAN job, grid cells,
-- 3-report floor, coarsened centres"). NEW TABLES ONLY; no existing table is
-- altered. Until this is applied the API clusters on every request, as before.
-- Backend-only (service_role): RLS on, no client policies.
-- Aggregates only: no report ids, no report text, no exact locations.

begin;

create table public.hotspot_runs (
  country text not null check (country ~ '^[a-z]{2}$'),
  time_period text not null check (time_period in
    ('all','morning','afternoon','evening','night','late_night','unknown')),
  window_days integer not null check (window_days between 1 and 365),
  computed_at timestamptz not null,
  suppressed_area_count integer not null check (suppressed_area_count >= 0),
  primary key (country, time_period, window_days)
);

create table public.hotspot_areas (
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  time_period text not null,
  window_days integer not null,
  computed_at timestamptz not null,
  area_id text not null,
  cell_id text not null check (cell_id ~ '^[0-9b-hjkmnp-z]{4,12}$'),  -- geohash of the published centre
  centre_latitude double precision not null check (centre_latitude between -90 and 90),
  centre_longitude double precision not null check (centre_longitude between -180 and 180),
  radius_m double precision not null check (radius_m >= 500),
  report_count integer not null check (report_count >= 3),           -- the publication floor
  intensity double precision not null check (intensity between 0 and 1),
  incident_categories jsonb not null default '[]'::jsonb check (jsonb_typeof(incident_categories) = 'array'),
  safety_concerns jsonb not null default '[]'::jsonb check (jsonb_typeof(safety_concerns) = 'array'),
  peak_time_period text,
  most_recent_report_days_ago integer not null check (most_recent_report_days_ago >= 0),
  mean_confidence double precision check (mean_confidence between 0 and 1),
  evidence_level text not null check (evidence_level in ('insufficient','limited','moderate')),
  primary key (country, time_period, window_days, computed_at, area_id)
);
create index hotspot_areas_cell_idx on public.hotspot_areas (country, region, cell_id);

do $$
declare t text;
begin
  foreach t in array array['hotspot_runs','hotspot_areas'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on table public.%I from public, anon, authenticated', t);
    execute format('grant select, insert, update, delete on table public.%I to service_role', t);
  end loop;
end $$;

commit;
