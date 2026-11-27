begin;

-- This curated reference table contains no report-derived or user-derived data.
create table public.support_resources (
  resource_id uuid primary key,
  country text not null check (country = 'lk'),
  category text not null check (
    category in (
      'counseling', 'legal_aid', 'shelter', 'helpline',
      'police', 'women_bureau', 'medical'
    )
  ),
  name_si text not null check (char_length(btrim(name_si)) between 1 and 200),
  name_ta text not null check (char_length(btrim(name_ta)) between 1 and 200),
  name_en text not null check (char_length(btrim(name_en)) between 1 and 200),
  contact_details jsonb not null check (
    jsonb_typeof(contact_details) = 'object'
    and octet_length(contact_details::text) <= 8192
  ),
  languages_supported text[] not null check (
    cardinality(languages_supported) between 1 and 3
    and languages_supported <@ array['si', 'ta', 'en']::text[]
  ),
  districts_served text[] not null check (
    cardinality(districts_served) between 1 and 25
    and array_position(districts_served, null) is null
  ),
  hours text not null check (char_length(btrim(hours)) between 1 and 300),
  hours_language text not null check (hours_language in ('si', 'ta', 'en')),
  source_url text not null check (
    char_length(source_url) between 9 and 2048
    and source_url ~ '^https://'
  ),
  verified_by text not null check (char_length(btrim(verified_by)) between 1 and 128),
  verified_at timestamptz not null,
  reverify_by timestamptz not null,
  active boolean not null default false,
  created_at timestamptz not null default now(),
  check (reverify_by > verified_at)
);

create index support_resources_lookup_idx
  on public.support_resources (country, category, active, reverify_by);

alter table public.support_resources enable row level security;
revoke all on table public.support_resources from public, anon, authenticated;
revoke all on table public.support_resources from service_role;
create policy support_resources_service_role_read
  on public.support_resources for select to service_role using (true);
grant select on table public.support_resources to service_role;

commit;
notify pgrst, 'reload schema';
