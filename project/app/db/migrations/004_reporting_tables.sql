-- Applied manually in Supabase SQL Editor. Legacy public.reports (0 rows) was dropped first.

begin;

-- Helper checks ------------------------------------------------------------
create or replace function public.report_location_shape_ok(
  p_kind text, p_district text, p_grid text,
  p_lat double precision, p_lng double precision, p_res integer
) returns boolean language sql immutable set search_path = ''
as $$
  select case
    when p_kind is null then p_district is null and p_grid is null and p_lat is null
         and p_lng is null and p_res is null
    when p_kind = 'district' then p_district is not null and char_length(p_district) between 1 and 64
         and p_grid is null and p_lat is null and p_lng is null and p_res is null
    when p_kind = 'coarse_point' then p_district is null and p_grid is not null
         and char_length(p_grid) between 1 and 128 and p_lat is not null and p_lng is not null
         and p_lat between -90 and 90 and p_lng between -180 and 180 and p_res = 1000
    else false
  end;
$$;

-- Coarse guard only: the app's strict schemas stay the real validator.
create or replace function public.report_addition_payload_ok(p_kind text, p_payload jsonb)
returns boolean language plpgsql immutable set search_path = ''
as $$
declare v_key text;
begin
  if jsonb_typeof(p_payload) is distinct from 'object' or pg_column_size(p_payload) > 8192 then
    return false;
  end if;
  if p_kind = 'tap_details' then
    if p_payload = '{}'::jsonb then return false; end if;
    for v_key in select jsonb_object_keys(p_payload) loop
      if v_key not in ('lighting','crowd','setting','transport') then return false; end if;
      if jsonb_typeof(p_payload -> v_key) is distinct from 'string'
         or char_length(p_payload ->> v_key) > 64 then return false; end if;
    end loop;
    return true;
  elsif p_kind = 'followup_skipped' then
    for v_key in select jsonb_object_keys(p_payload) loop
      if v_key not in ('round','question_set_id') then return false; end if;
    end loop;
    return p_payload -> 'round' is not null and p_payload -> 'question_set_id' is not null
      and jsonb_typeof(p_payload -> 'round') = 'number' and (p_payload ->> 'round') in ('1','2');
  elsif p_kind = 'followup_answers' then
    for v_key in select jsonb_object_keys(p_payload) loop
      if v_key not in ('round','answers') then return false; end if;
    end loop;
    return p_payload -> 'round' is not null and p_payload -> 'answers' is not null
      and jsonb_typeof(p_payload -> 'round') = 'number' and (p_payload ->> 'round') in ('1','2')
      and jsonb_typeof(p_payload -> 'answers') = 'array'
      and jsonb_array_length(p_payload -> 'answers') between 1 and 3;
  end if;
  return false;
end;
$$;

create or replace function public.report_forbid_update() returns trigger
language plpgsql set search_path = ''
as $$ begin raise exception 'append_only'; end; $$;

-- Private draft coordination (content-free) ---------------------------------
create table public.report_draft_state (
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  draft_id uuid not null,
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  latest_source_revision integer not null check (latest_source_revision >= 1),
  generation bigint not null check (generation >= 1),
  current_preparation_id uuid,
  updated_at timestamptz not null default now(),
  expires_at timestamptz not null,
  primary key (owner_hash, draft_id, country, region),
  unique (owner_hash, draft_id)
);
create index report_draft_state_expiry_idx on public.report_draft_state (expires_at);

-- Short-lived ready content (redacted only) ----------------------------------
create table public.report_preparations (
  id uuid primary key default gen_random_uuid(),
  draft_id uuid not null,
  operation_id uuid not null,
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  source_revision integer not null check (source_revision >= 1),
  generation bigint not null check (generation >= 1),
  input_method text not null check (input_method in ('text','voice')),
  redacted_source_text text not null
    check (char_length(redacted_source_text) between 1 and 2000 and redacted_source_text = btrim(redacted_source_text)),
  english_text text not null
    check (char_length(english_text) between 1 and 2000 and english_text = btrim(english_text)),
  language text not null check (language in ('si','ta','en','si_en','ta_en','unknown')),
  language_source text not null check (language_source in ('detected','user')),
  translation_status text not null check (translation_status in ('translated','not_required')),
  location_kind text check (location_kind in ('district','coarse_point')),
  district_id text,
  grid_id text,
  centroid_latitude double precision,
  centroid_longitude double precision,
  resolution_m integer,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  check (expires_at > created_at),
  check (translation_status = 'translated' or english_text = redacted_source_text),
  check (public.report_location_shape_ok(location_kind, district_id, grid_id,
         centroid_latitude, centroid_longitude, resolution_m)),
  unique (owner_hash, country, region, operation_id),
  unique (owner_hash, country, region, draft_id, generation),
  foreign key (owner_hash, draft_id, country, region)
    references public.report_draft_state (owner_hash, draft_id, country, region) on delete cascade
);
create index report_preparations_expiry_idx on public.report_preparations (expires_at);
alter table public.report_draft_state
  add constraint report_draft_state_current_prep_fkey
  foreign key (current_preparation_id) references public.report_preparations (id) on delete set null;

-- Reports: identity-free original and lifecycle -----------------------------
create table public.reports (
  id uuid primary key default gen_random_uuid(),
  reference_code text not null unique check (reference_code ~ '^[A-Z0-9-]{8,32}$'),
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  status text not null default 'received' check (status in ('received','withdrawn')),
  received_at timestamptz not null default now(),
  withdrawn_at timestamptz,
  source_revision integer not null check (source_revision >= 1),
  input_method text not null check (input_method in ('text','voice')),
  subject text not null check (subject in ('me','someone_else')),
  redacted_source_text text not null
    check (char_length(redacted_source_text) between 1 and 2000 and redacted_source_text = btrim(redacted_source_text)),
  english_text text not null
    check (char_length(english_text) between 1 and 2000 and english_text = btrim(english_text)),
  language text not null check (language in ('si','ta','en','si_en','ta_en','unknown')),
  language_source text not null check (language_source in ('detected','user')),
  translation_status text not null check (translation_status in ('translated','not_required')),
  time_period text not null default 'unknown'
    check (time_period in ('morning','afternoon','evening','night','late_night','unknown')),
  incident_date date,
  incident_clock_time time,
  incident_timezone text check (char_length(incident_timezone) between 1 and 64),
  location_kind text check (location_kind in ('district','coarse_point')),
  district_id text,
  grid_id text,
  centroid_latitude double precision,
  centroid_longitude double precision,
  resolution_m integer,
  unique (id, country, region),
  check ((status = 'received' and withdrawn_at is null) or (status = 'withdrawn' and withdrawn_at is not null)),
  check (incident_clock_time is null
         or (incident_timezone is not null and extract(second from incident_clock_time) = 0)),
  check (translation_status = 'translated' or english_text = redacted_source_text),
  check (public.report_location_shape_ok(location_kind, district_id, grid_id,
         centroid_latitude, centroid_longitude, resolution_m))
);
create index reports_lifecycle_idx on public.reports (country, region, status, received_at, id);
create index reports_eligible_idx on public.reports (country, region, grid_id)
  where status = 'received' and location_kind = 'coarse_point';

create or replace function public.reports_guard_update() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if (new.id, new.reference_code, new.country, new.region, new.received_at, new.source_revision,
      new.input_method, new.subject, new.redacted_source_text, new.english_text, new.language,
      new.language_source, new.translation_status, new.time_period, new.incident_date,
      new.incident_clock_time, new.incident_timezone, new.location_kind, new.district_id,
      new.grid_id, new.centroid_latitude, new.centroid_longitude, new.resolution_m)
     is distinct from
     (old.id, old.reference_code, old.country, old.region, old.received_at, old.source_revision,
      old.input_method, old.subject, old.redacted_source_text, old.english_text, old.language,
      old.language_source, old.translation_status, old.time_period, old.incident_date,
      old.incident_clock_time, old.incident_timezone, old.location_kind, old.district_id,
      old.grid_id, old.centroid_latitude, old.centroid_longitude, old.resolution_m) then
    raise exception 'report_immutable';
  end if;
  if old.status = 'withdrawn' and (new.status <> 'withdrawn' or new.withdrawn_at is distinct from old.withdrawn_at) then
    raise exception 'withdrawal_final';
  end if;
  return new;
end;
$$;
create trigger reports_guard_update before update on public.reports
  for each row execute function public.reports_guard_update();

-- Private owner link (HMAC only, no user id) ----------------------------------
create table public.report_owners (
  report_id uuid primary key,
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  country text not null,
  region text not null,
  created_at timestamptz not null default now(),
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  unique (report_id, owner_hash, country, region)
);
create index report_owners_lookup_idx on public.report_owners (owner_hash, country, region, created_at, report_id);

-- Immutable consent history ------------------------------------------------------
create table public.report_consents (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null,
  country text not null,
  region text not null,
  decision_number bigint not null check (decision_number >= 1),
  choice text not null check (choice in ('anonymous','share_identity')),
  consent_notice_version text not null check (char_length(consent_notice_version) between 1 and 64),
  notice_locale text not null check (notice_locale in ('en','si','ta')),
  decided_at timestamptz not null default now(),
  provenance text not null check (provenance in ('create','user_change','withdrawal')),
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  unique (report_id, decision_number),
  unique (id, report_id, country, region, choice)
);
create trigger report_consents_append_only before update on public.report_consents
  for each row execute function public.report_forbid_update();

-- Restricted vault: exists only while identity sharing is consented -----------------
create table public.reporter_identities (
  report_id uuid primary key,
  user_id uuid not null references auth.users (id) on delete cascade,
  consent_id uuid not null,
  consent_choice text not null default 'share_identity' check (consent_choice = 'share_identity'),
  country text not null,
  region text not null,
  created_at timestamptz not null default now(),
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  foreign key (consent_id, report_id, country, region, consent_choice)
    references public.report_consents (id, report_id, country, region, choice) on delete cascade
);
create index reporter_identities_user_idx on public.reporter_identities (user_id);

-- Follow-up rounds ----------------------------------------------------------------------
create table public.report_followups (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null,
  country text not null,
  region text not null,
  round smallint not null check (round in (1,2)),
  state text not null default 'pending'
    check (state in ('pending','ready','unavailable','answered','skipped','cancelled')),
  questions jsonb not null default '[]'::jsonb
    check (jsonb_typeof(questions) = 'array' and pg_column_size(questions) <= 8192),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  closed_at timestamptz,
  generation_token uuid not null default gen_random_uuid(),
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  unique (report_id, round),
  unique (id, report_id, country, region),
  check ((state in ('ready','answered','skipped') and jsonb_array_length(questions) between 1 and 3)
      or (state in ('pending','unavailable','cancelled') and jsonb_array_length(questions) = 0)),
  check ((state in ('answered','skipped','cancelled')) = (closed_at is not null))
);
create index report_followups_work_idx on public.report_followups (country, region, state, updated_at);

-- Immutable post-submit additions --------------------------------------------------------
create table public.report_additions (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null,
  country text not null,
  region text not null,
  created_at timestamptz not null default now(),
  kind text not null check (kind in ('tap_details','followup_answers','followup_skipped')),
  status text not null default 'ready' check (status = 'ready'),
  question_set_id uuid,
  payload jsonb not null,
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  foreign key (question_set_id, report_id, country, region)
    references public.report_followups (id, report_id, country, region) on delete cascade,
  check ((kind = 'tap_details' and question_set_id is null)
      or (kind in ('followup_answers','followup_skipped') and question_set_id is not null)),
  check (public.report_addition_payload_ok(kind, payload))
);
create unique index report_additions_one_per_set_idx on public.report_additions (question_set_id)
  where question_set_id is not null;
create index report_additions_page_idx on public.report_additions (report_id, country, region, created_at, id);
create trigger report_additions_append_only before update on public.report_additions
  for each row execute function public.report_forbid_update();

-- Private idempotency (outcome references only) --------------------------------------------
create table public.report_idempotency_keys (
  id uuid primary key default gen_random_uuid(),
  idempotency_key uuid not null,
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  operation_kind text not null
    check (operation_kind in ('create','details','followup_answers','consent','withdraw','delete','prepare')),
  target_id uuid not null,
  country text not null,
  region text not null,
  payload_digest text not null check (payload_digest ~ '^[0-9a-f]{64}$'),
  state text not null default 'completed' check (state in ('in_progress','completed')),
  lease_token uuid,
  lease_expires_at timestamptz,
  result_kind text check (result_kind in ('report','addition','preparation','consent','none')),
  result_id uuid,
  http_status smallint,
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  unique (owner_hash, country, region, operation_kind, target_id, idempotency_key)
);
create index report_idempotency_expiry_idx on public.report_idempotency_keys (expires_at);

-- Content-free operation claims (prepare, transcribe) ------------------------------------------
create table public.report_operation_claims (
  operation_id uuid not null,
  operation_kind text not null check (operation_kind in ('prepare','transcribe')),
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  draft_id uuid not null,
  country text not null,
  region text not null,
  state text not null default 'in_progress'
    check (state in ('in_progress','completed','failed','superseded')),
  lease_token uuid not null default gen_random_uuid(),
  lease_expires_at timestamptz not null,
  generation bigint,
  result_id uuid,
  transcription_id uuid,
  voice_language text check (voice_language in ('si','ta','en')),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  primary key (owner_hash, country, region, operation_id)
);
create index report_operation_claims_expiry_idx on public.report_operation_claims (expires_at);

-- Durable creation binding (kept for the life of the report) -----------------------------------
create table public.report_submission_bindings (
  report_id uuid primary key,
  owner_hash text not null,
  draft_id uuid not null,
  preparation_id uuid not null unique,
  country text not null,
  region text not null,
  created_at timestamptz not null default now(),
  unique (owner_hash, draft_id),
  foreign key (report_id, owner_hash, country, region)
    references public.report_owners (report_id, owner_hash, country, region) on delete cascade
);

-- Minimal tombstone left after deletion (bounded window) -----------------------------------------
create table public.report_deletion_tombstones (
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  draft_id uuid not null,
  preparation_id uuid not null,
  country text not null,
  region text not null,
  outcome text not null default 'deleted' check (outcome = 'deleted'),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null,
  primary key (owner_hash, draft_id)
);
create index report_tombstones_prep_idx on public.report_deletion_tombstones (preparation_id);

-- Reference-only invalidation outbox (no text, no identity) ------------------------------------------
create table public.report_outbox (
  id bigint generated always as identity primary key,
  event_type text not null check (event_type in ('hotspot_invalidate','district_total_invalidate')),
  country text not null,
  region text not null,
  report_id uuid,
  grid_id text,
  district_id text,
  generation bigint not null default ((extract(epoch from clock_timestamp()) * 1000)::bigint),
  created_at timestamptz not null default now(),
  delivered_at timestamptz,
  check ((event_type = 'hotspot_invalidate' and grid_id is not null)
      or (event_type = 'district_total_invalidate' and district_id is not null))
);
create index report_outbox_pending_idx on public.report_outbox (delivered_at, created_at);

-- Only reports that may feed maps, clustering and route exposure --------------------------------------
create view public.hotspot_eligible_reports with (security_invoker = true) as
  select r.id as report_id, r.country, r.region, r.grid_id, r.centroid_latitude,
         r.centroid_longitude, r.resolution_m, r.time_period, r.received_at
  from public.reports r
  where r.status = 'received' and r.location_kind = 'coarse_point'
    and r.grid_id is not null and r.centroid_latitude is not null and r.centroid_longitude is not null;

-- Lock everything: backend (service_role) only, no policies -------------------------------------------
do $$
declare t text;
begin
  foreach t in array array['report_draft_state','report_preparations','reports','report_owners',
    'report_consents','reporter_identities','report_followups','report_additions',
    'report_idempotency_keys','report_operation_claims','report_submission_bindings',
    'report_deletion_tombstones','report_outbox']
  loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on table public.%I from public, anon, authenticated', t);
    execute format('grant select, insert, update, delete on table public.%I to service_role', t);
  end loop;
end $$;
revoke all on public.hotspot_eligible_reports from public, anon, authenticated;
grant select on public.hotspot_eligible_reports to service_role;
grant usage, select on sequence public.report_outbox_id_seq to service_role;

commit;