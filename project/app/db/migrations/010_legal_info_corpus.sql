begin;

-- Curated public-source data only; no report-derived or user-derived values.
create table public.legal_reviewers (
  reviewer_id uuid primary key,
  reviewer_name text not null check (char_length(btrim(reviewer_name)) between 1 and 200),
  qualification_basis text not null check (
    char_length(btrim(qualification_basis)) between 1 and 500
  ),
  qualification_scopes text[] not null check (
    cardinality(qualification_scopes) between 1 and 3
    and qualification_scopes <@ array[
      'source_text', 'source_provenance', 'retrieval_taxonomy'
    ]::text[]
    and array_position(qualification_scopes, null) is null
  ),
  approved_by text not null check (char_length(btrim(approved_by)) between 1 and 128),
  approved_at timestamptz not null,
  reverify_by timestamptz not null,
  active boolean not null default false,
  check (reverify_by > approved_at)
);

create table public.legal_sources (
  source_id uuid primary key,
  title text not null check (char_length(btrim(title)) between 1 and 200),
  jurisdiction text not null check (jurisdiction = 'LK'),
  citation text not null check (char_length(btrim(citation)) between 1 and 400),
  source_url text not null check (
    char_length(source_url) between 9 and 2048
    and source_url ~ '^https://'
  ),
  language text not null check (language in ('si', 'ta', 'en')),
  version text not null check (char_length(btrim(version)) between 1 and 100),
  version_date date not null,
  retrieved_at timestamptz not null,
  verified_by uuid not null references public.legal_reviewers(reviewer_id),
  verified_at timestamptz not null,
  reverify_by timestamptz not null,
  active boolean not null default false,
  legal_categories text[] not null check (
    cardinality(legal_categories) between 1 and 12
    and legal_categories <@ array[
      'harassment', 'sexual_violence', 'physical_violence', 'threats', 'property',
      'personal_safety', 'reporting_procedure', 'injury', 'weapon', 'child_safety',
      'self_reporting', 'third_party_reporting'
    ]::text[]
    and array_position(legal_categories, null) is null
  ),
  incident_types text[] not null check (
    cardinality(incident_types) between 1 and 11
    and incident_types <@ array[
      'verbal_harassment', 'physical_harassment', 'stalking', 'indecent_exposure',
      'sexual_assault', 'assault', 'threat', 'theft', 'unsafe_environment',
      'other', 'unknown'
    ]::text[]
    and array_position(incident_types, null) is null
  ),
  red_flags text[] not null default '{}' check (
    cardinality(red_flags) <= 7
    and red_flags <@ array[
      'sexual_violence', 'weapon', 'injury', 'threat_to_life', 'minor_involved',
      'repeated_offender', 'in_danger_now'
    ]::text[]
    and array_position(red_flags, null) is null
  ),
  subjects text[] not null check (
    cardinality(subjects) between 1 and 2
    and subjects <@ array['me', 'someone_else']::text[]
    and array_position(subjects, null) is null
  ),
  authority_types text[] not null default '{}' check (
    cardinality(authority_types) <= 3
    and authority_types <@ array['police', 'women_bureau', 'legal_aid']::text[]
    and array_position(authority_types, null) is null
  ),
  check (reverify_by > verified_at),
  check (retrieved_at <= verified_at)
);

create table public.legal_source_chunks (
  chunk_id uuid primary key,
  source_id uuid not null references public.legal_sources(source_id) on delete cascade,
  chunk_index integer not null check (chunk_index >= 0),
  source_title text not null check (char_length(btrim(source_title)) between 1 and 200),
  source_citation text not null check (
    char_length(btrim(source_citation)) between 1 and 400
  ),
  source_url text not null check (
    char_length(source_url) between 9 and 2048
    and source_url ~ '^https://'
  ),
  language text not null check (language in ('si', 'ta', 'en')),
  source_version text not null check (
    char_length(btrim(source_version)) between 1 and 100
  ),
  source_version_date date not null,
  source_verified_at timestamptz not null,
  provision_citation text not null check (
    char_length(btrim(provision_citation)) between 1 and 200
  ),
  passage text not null check (char_length(btrim(passage)) between 1 and 1000),
  legal_categories text[] not null check (
    cardinality(legal_categories) between 1 and 12
    and legal_categories <@ array[
      'harassment', 'sexual_violence', 'physical_violence', 'threats', 'property',
      'personal_safety', 'reporting_procedure', 'injury', 'weapon', 'child_safety',
      'self_reporting', 'third_party_reporting'
    ]::text[]
    and array_position(legal_categories, null) is null
  ),
  incident_types text[] not null check (
    cardinality(incident_types) between 1 and 11
    and incident_types <@ array[
      'verbal_harassment', 'physical_harassment', 'stalking', 'indecent_exposure',
      'sexual_assault', 'assault', 'threat', 'theft', 'unsafe_environment',
      'other', 'unknown'
    ]::text[]
    and array_position(incident_types, null) is null
  ),
  red_flags text[] not null default '{}' check (
    cardinality(red_flags) <= 7
    and red_flags <@ array[
      'sexual_violence', 'weapon', 'injury', 'threat_to_life', 'minor_involved',
      'repeated_offender', 'in_danger_now'
    ]::text[]
    and array_position(red_flags, null) is null
  ),
  subjects text[] not null check (
    cardinality(subjects) between 1 and 2
    and subjects <@ array['me', 'someone_else']::text[]
    and array_position(subjects, null) is null
  ),
  unique (source_id, chunk_index)
);

create index legal_sources_servable_idx
  on public.legal_sources (jurisdiction, language, active, reverify_by);
create index legal_reviewers_servable_idx
  on public.legal_reviewers (active, reverify_by);
create index legal_source_chunks_categories_idx
  on public.legal_source_chunks using gin (legal_categories);
create index legal_source_chunks_incidents_idx
  on public.legal_source_chunks using gin (incident_types);
create index legal_source_chunks_red_flags_idx
  on public.legal_source_chunks using gin (red_flags);
create index legal_source_chunks_subjects_idx
  on public.legal_source_chunks using gin (subjects);
create index legal_source_chunks_source_idx
  on public.legal_source_chunks (source_id, chunk_index);

alter table public.legal_reviewers enable row level security;
alter table public.legal_sources enable row level security;
alter table public.legal_source_chunks enable row level security;
revoke all on table public.legal_reviewers from public, anon, authenticated;
revoke all on table public.legal_sources from public, anon, authenticated;
revoke all on table public.legal_source_chunks from public, anon, authenticated;
revoke all on table public.legal_reviewers from service_role;
revoke all on table public.legal_sources from service_role;
revoke all on table public.legal_source_chunks from service_role;
create policy legal_reviewers_service_role_read
  on public.legal_reviewers for select to service_role using (true);
create policy legal_sources_service_role_read
  on public.legal_sources for select to service_role using (true);
create policy legal_source_chunks_service_role_read
  on public.legal_source_chunks for select to service_role using (true);
grant select on table public.legal_reviewers to service_role;
grant select on table public.legal_sources to service_role;
grant select on table public.legal_source_chunks to service_role;

commit;
notify pgrst, 'reload schema';
