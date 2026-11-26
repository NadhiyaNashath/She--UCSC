-- PROPOSED by owner A for owner B's review. NOT YET APPLIED OR EXECUTED against Supabase.
-- Tables used by app/modules/journeys/store.py (SupabaseJourneyStore).
-- Backend-only (service_role), like the reporting tables: RLS on, no client policies.
--
-- Privacy design:
--   * share tokens are stored only as SHA-256 hex; the raw token is shown once to the traveller;
--   * share_points keeps ONLY the latest shared position per session (primary key session_id),
--     never a track log, and the row is deleted when sharing stops;
--   * positions exist only while a share is live; journeys hold the planned route, not GPS history;
--   * nothing here references reports, report owners or the identity vault.

begin;

create table public.journeys (
  id uuid primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  mode text not null check (mode in ('walk','drive')),
  status text not null default 'active' check (status in ('active','arrived','stopped')),
  destination_latitude double precision not null check (destination_latitude between -90 and 90),
  destination_longitude double precision not null check (destination_longitude between -180 and 180),
  destination_label text not null default '' check (char_length(destination_label) <= 80),
  -- [[lat, lng], ...] of the chosen planned route, bounded.
  geometry jsonb not null check (jsonb_typeof(geometry) = 'array' and jsonb_array_length(geometry) between 2 and 2000),
  eta_minutes double precision not null check (eta_minutes between 0 and 1440),
  started_at timestamptz not null default now(),
  expires_at timestamptz not null,
  ended_at timestamptz,
  check (expires_at > started_at),
  check ((status = 'stopped') = (ended_at is not null))
);
create index journeys_user_idx on public.journeys (user_id, started_at desc);
create index journeys_expiry_idx on public.journeys (expires_at) where status <> 'stopped';

create table public.share_sessions (
  id uuid primary key,
  journey_id uuid not null references public.journeys (id) on delete cascade,
  token_hash text not null unique check (token_hash ~ '^[0-9a-f]{64}$'),
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  revoked_at timestamptz,
  check (expires_at > created_at)
);
create index share_sessions_journey_idx on public.share_sessions (journey_id) where revoked_at is null;
create index share_sessions_expiry_idx on public.share_sessions (expires_at) where revoked_at is null;

create table public.share_points (
  session_id uuid primary key references public.share_sessions (id) on delete cascade,
  latitude double precision not null check (latitude between -90 and 90),
  longitude double precision not null check (longitude between -180 and 180),
  accuracy_m double precision check (accuracy_m between 0 and 10000),
  recorded_at timestamptz not null
);

-- Route Risk advice produced by the background route graph. Aggregate tool output only.
create table public.route_advice (
  case_id uuid primary key,
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  status text not null check (status in ('pending','ready','unavailable')),
  route_tools jsonb not null default '[]'::jsonb check (jsonb_typeof(route_tools) = 'array'),
  summary text not null default '' check (char_length(summary) <= 2000),
  advice text check (char_length(advice) <= 2000),
  source text check (source in ('route_risk_agent','template')),
  -- Journey situation (mode, time of day, extra-time limit, language) and the
  -- area report-count lookup. Aggregates only: no coordinates, no identity.
  context jsonb not null default '{}'::jsonb check (jsonb_typeof(context) = 'object'),
  corridor jsonb not null default '[]'::jsonb check (jsonb_typeof(corridor) = 'array'),
  evidence_quality text check (evidence_quality in ('insufficient','limited','sufficient')),
  -- Route graph trace: one entry per agent message (sender, receiver, content, time, latency).
  trace jsonb not null default '[]'::jsonb check (jsonb_typeof(trace) = 'array'),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null
);
create index route_advice_expiry_idx on public.route_advice (expires_at);

-- Lock everything: backend (service_role) only, no policies.
do $$
declare t text;
begin
  foreach t in array array['journeys','share_sessions','share_points','route_advice'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on table public.%I from public, anon, authenticated', t);
    execute format('grant select, insert, update, delete on table public.%I to service_role', t);
  end loop;
end $$;

-- Maintenance (run periodically, e.g. pg_cron every 5 minutes): remove expired positions,
-- end abandoned journeys and drop stale advice. Expired links already return 404 without it.
create or replace function public.purge_expired_journey_data() returns void
language sql security definer set search_path = '' as $$
  delete from public.share_points p using public.share_sessions s
    where p.session_id = s.id and (s.expires_at <= now() or s.revoked_at is not null);
  update public.journeys set status = 'stopped', ended_at = now()
    where status <> 'stopped' and expires_at <= now();
  delete from public.route_advice where expires_at <= now();
$$;
revoke all on function public.purge_expired_journey_data() from public, anon, authenticated;
grant execute on function public.purge_expired_journey_data() to service_role;

commit;
