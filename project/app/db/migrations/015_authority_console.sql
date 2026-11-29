-- Owner C draft for B's review: the authority console's officer access and decision log.
-- Requires 004/005 (reports) and 006/007 (report_analyses, report_cases). Apply manually after B approves;
-- the API never applies migrations.
--
-- Builds on the incident-analysis tables instead of keeping a second case store:
--  * Cases are the rows the analysis worker already opens in report_cases (006). This migration adds no
--    column, constraint or trigger to existing tables. NEW TABLES AND FUNCTIONS ONLY.
--  * Officers reach cases only through officer_jurisdictions, checked inside every function. Their own regions
--    by default; every region of their countries read-only (the "whole country" view). Decisions and reporter
--    contact details stay within their own regions.
--  * Officers see what officer_case_summaries (006) exposes plus the report's date, language and coarse
--    area: the district, or the ~1 km privacy-grid cell and its centre (ARCHITECTURE rule 8.2 allows coarse
--    location to reach authority). Never report text, owner hash, a finer position or traces. Identity only
--    under current consent.
--  * Decisions move report_cases.state and append to authority_actions in one transaction.
--  * The action log is append-only: no client access, no update, no direct delete. Deleting the report
--    (or its case) cascades to its log entries (report-derived content purge).
--  * Hotspot areas are not computed here: the API reuses the hotspots module's published areas (014), so
--    officers and travellers see the same map. District totals come from district-only reports, >= 3.

begin;

-- Officer jurisdiction, provisioned by an administrator like the officer role itself ---------------
create table public.officer_jurisdictions (
  officer_id uuid not null references auth.users (id) on delete cascade,
  country text not null check (country ~ '^[a-z]{2}$'),
  region text not null check (char_length(region) between 1 and 64),
  created_at timestamptz not null default now(),
  primary key (officer_id, country, region)
);

-- Append-only officer action log ------------------------------------------------------------------------
-- officer_id has no FK so the log outlives an officer account; officer_email is a snapshot of who acted.
create table public.authority_actions (
  id uuid primary key default gen_random_uuid(),
  case_id uuid not null references public.report_cases (id) on delete cascade,
  country text not null,
  region text not null,
  officer_id uuid not null,
  officer_email text not null check (char_length(officer_email) between 3 and 320),
  decision text not null check (decision in ('confirm','dismiss','request_info')),
  reason text not null check (char_length(reason) between 1 and 1000 and reason = btrim(reason)),
  state_after text not null check (state_after in ('info_requested','confirmed','dismissed')),
  idempotency_key uuid not null,
  payload_digest text not null check (payload_digest ~ '^[0-9a-f]{64}$'),
  recorded_at timestamptz not null default now(),
  unique (officer_id, idempotency_key)
);
create index authority_actions_page_idx on public.authority_actions (country, region, recorded_at desc, id desc);
create index authority_actions_case_idx on public.authority_actions (case_id, recorded_at desc, id desc);

-- No edits ever. A delete is allowed only as a cascade (nested trigger depth), never directly.
create or replace function public.authority_actions_append_only() returns trigger
language plpgsql set search_path = ''
as $$
begin
  if tg_op = 'UPDATE' or pg_catalog.pg_trigger_depth() < 2 then
    raise exception 'authority_action_append_only';
  end if;
  return old;
end;
$$;
create trigger authority_actions_append_only before update or delete on public.authority_actions
  for each row execute function public.authority_actions_append_only();

-- Shared checks ------------------------------------------------------------------------------------------------
-- The officer has at least one jurisdiction row.
create or replace function public.authority_require_jurisdiction(p_officer_id uuid) returns void
language plpgsql stable security invoker set search_path = ''
as $$
begin
  if p_officer_id is null or not exists (
    select 1 from public.officer_jurisdictions j where j.officer_id = p_officer_id
  ) then
    raise exception 'no_jurisdiction';
  end if;
end;
$$;

-- The officer's own area: decisions and reporter contact details need this.
create or replace function public.authority_in_jurisdiction(p_officer_id uuid, p_country text, p_region text)
returns boolean language sql stable security invoker set search_path = ''
as $$
  select exists (select 1 from public.officer_jurisdictions j
                  where j.officer_id = p_officer_id and j.country = p_country and j.region = p_region);
$$;

-- Read-only visibility: any region of a country in which the officer has a jurisdiction ("whole country" view).
create or replace function public.authority_can_view(p_officer_id uuid, p_country text)
returns boolean language sql stable security invoker set search_path = ''
as $$
  select exists (select 1 from public.officer_jurisdictions j
                  where j.officer_id = p_officer_id and j.country = p_country);
$$;

-- Cases visible to an officer, report not withdrawn. p_everywhere = false: the officer's own regions only;
-- true: every region of the officer's countries, read-only outside their own (in_jurisdiction says which).
-- Analysis fields are null when the analysis failed (reason analysis_failed): a human still reviews the case.
create or replace function public.authority_list_cases(
  p_officer_id uuid, p_limit integer, p_after_created timestamptz default null, p_after_id uuid default null,
  p_everywhere boolean default false
) returns table (
  id uuid, reference_code text, country text, region text, state text, priority text, reason text,
  analysis_state text, incident_type text, severity text, confidence numeric, red_flags text[],
  missing_details text[], summary_en text, subject text, location_kind text, district_id text,
  grid_id text, cell_latitude double precision, cell_longitude double precision, time_period text,
  incident_date date, received_at timestamptz, language text,
  created_at timestamptz, updated_at timestamptz, in_jurisdiction boolean
) language plpgsql stable security invoker set search_path = ''
as $$
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_limit is null or p_limit < 1 or p_limit > 101 or (p_after_created is null) <> (p_after_id is null)
     or p_everywhere is null then
    raise exception 'invalid_input';
  end if;
  return query
    select c.id, r.reference_code, c.country, c.region, c.state, c.priority, c.reason,
           a.state, a.incident_type, a.severity, a.confidence, a.red_flags, a.missing_details, a.summary_en,
           r.subject, r.location_kind, r.district_id, r.grid_id,
           case when r.location_kind = 'coarse_point' then r.centroid_latitude end,
           case when r.location_kind = 'coarse_point' then r.centroid_longitude end,
           r.time_period, r.incident_date,
           r.received_at, r.language, c.created_at, c.updated_at,
           public.authority_in_jurisdiction(p_officer_id, c.country, c.region)
      from public.report_cases c
      join public.reports r on r.id = c.report_id and r.country = c.country and r.region = c.region
      left join public.report_analyses a on a.report_id = c.report_id
     where r.status = 'received'
       and (case when p_everywhere then public.authority_can_view(p_officer_id, c.country)
                 else public.authority_in_jurisdiction(p_officer_id, c.country, c.region) end)
       and (p_after_created is null or (c.created_at, c.id) < (p_after_created, p_after_id))
     order by c.created_at desc, c.id desc
     limit p_limit;
end;
$$;

-- One case, from any region of the officer's countries. identity_user_id is returned only in the officer's own
-- area and only while the reporter currently consents; the API resolves it to name/email at view time and never
-- returns the ID itself.
create or replace function public.authority_get_case(p_officer_id uuid, p_case_id uuid)
returns table (
  id uuid, reference_code text, country text, region text, state text, priority text, reason text,
  analysis_state text, incident_type text, severity text, confidence numeric, red_flags text[],
  missing_details text[], summary_en text, subject text, location_kind text, district_id text,
  grid_id text, cell_latitude double precision, cell_longitude double precision, time_period text,
  incident_date date, received_at timestamptz, language text,
  created_at timestamptz, updated_at timestamptz, in_jurisdiction boolean, identity_user_id uuid
) language plpgsql stable security invoker set search_path = ''
as $$
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  return query
    select c.id, r.reference_code, c.country, c.region, c.state, c.priority, c.reason,
           a.state, a.incident_type, a.severity, a.confidence, a.red_flags, a.missing_details, a.summary_en,
           r.subject, r.location_kind, r.district_id, r.grid_id,
           case when r.location_kind = 'coarse_point' then r.centroid_latitude end,
           case when r.location_kind = 'coarse_point' then r.centroid_longitude end,
           r.time_period, r.incident_date,
           r.received_at, r.language, c.created_at, c.updated_at, v.mine,
           case when v.mine then i.user_id end
      from public.report_cases c
      join public.reports r on r.id = c.report_id and r.country = c.country and r.region = c.region
      cross join lateral (select public.authority_in_jurisdiction(p_officer_id, c.country, c.region) as mine) v
      left join public.report_analyses a on a.report_id = c.report_id
      left join public.reporter_identities i
        on i.report_id = r.id and i.country = r.country and i.region = r.region
     where c.id = p_case_id and r.status = 'received'
       and public.authority_can_view(p_officer_id, c.country);
end;
$$;

-- Log entries, newest first. Without p_case_id: the officer's own regions only (the action log). With it: that
-- case's history, for any case the officer may view.
create or replace function public.authority_list_actions(
  p_officer_id uuid, p_limit integer, p_after_recorded timestamptz default null, p_after_id uuid default null,
  p_case_id uuid default null
) returns table (
  id uuid, case_id uuid, reference_code text, country text, region text, decision text, reason text,
  officer_email text, recorded_at timestamptz
) language plpgsql stable security invoker set search_path = ''
as $$
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_limit is null or p_limit < 1 or p_limit > 101 or (p_after_recorded is null) <> (p_after_id is null) then
    raise exception 'invalid_input';
  end if;
  return query
    select x.id, x.case_id, r.reference_code, x.country, x.region, x.decision, x.reason, x.officer_email,
           x.recorded_at
      from public.authority_actions x
      join public.report_cases c on c.id = x.case_id and c.country = x.country and c.region = x.region
      join public.reports r on r.id = c.report_id and r.country = c.country and r.region = c.region
     where r.status = 'received'
       and (case when p_case_id is null then public.authority_in_jurisdiction(p_officer_id, x.country, x.region)
                 else x.case_id = p_case_id and public.authority_can_view(p_officer_id, x.country) end)
       and (p_after_recorded is null or (x.recorded_at, x.id) < (p_after_recorded, p_after_id))
     order by x.recorded_at desc, x.id desc
     limit p_limit;
end;
$$;

-- Record a decision atomically: lock the case, replay a repeated request, refuse a closed case,
-- move report_cases.state and append the log entry in one transaction. Own area only: a case the officer may
-- only view is refused with outside_jurisdiction.
create or replace function public.authority_record_action(
  p_officer_id uuid, p_officer_email text, p_case_id uuid, p_decision text, p_reason text,
  p_idempotency_key uuid, p_payload_digest text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_case public.report_cases%rowtype;
  v_reference text;
  v_existing public.authority_actions%rowtype;
  v_state text;
  v_action public.authority_actions%rowtype;
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_decision is null or p_decision not in ('confirm','dismiss','request_info') or p_idempotency_key is null then
    raise exception 'invalid_input';
  end if;

  select c.* into v_case
    from public.report_cases c
    join public.reports r on r.id = c.report_id and r.country = c.country and r.region = c.region
   where c.id = p_case_id and r.status = 'received'
     and public.authority_can_view(p_officer_id, c.country)
   for update of c;
  if not found then raise exception 'case_not_found'; end if;
  if not public.authority_in_jurisdiction(p_officer_id, v_case.country, v_case.region) then
    raise exception 'outside_jurisdiction';
  end if;
  select r.reference_code into v_reference from public.reports r where r.id = v_case.report_id;

  select x.* into v_existing from public.authority_actions x
   where x.officer_id = p_officer_id and x.idempotency_key = p_idempotency_key;
  if found then
    if v_existing.case_id <> p_case_id or v_existing.payload_digest <> p_payload_digest then
      raise exception 'idempotency_conflict';
    end if;
    return to_jsonb(v_existing) - 'officer_id' - 'idempotency_key' - 'payload_digest' - 'state_after'
           || jsonb_build_object('reference_code', v_reference, 'case_state', v_case.state, 'replayed', true);
  end if;

  if v_case.state in ('confirmed','dismissed') then raise exception 'case_closed'; end if;
  v_state := case p_decision when 'confirm' then 'confirmed' when 'dismiss' then 'dismissed'
                             else 'info_requested' end;
  update public.report_cases c set state = v_state, updated_at = now() where c.id = p_case_id;
  insert into public.authority_actions
    (case_id, country, region, officer_id, officer_email, decision, reason, state_after,
     idempotency_key, payload_digest)
  values (p_case_id, v_case.country, v_case.region, p_officer_id, p_officer_email, p_decision, p_reason,
          v_state, p_idempotency_key, p_payload_digest)
  returning * into v_action;
  return to_jsonb(v_action) - 'officer_id' - 'idempotency_key' - 'payload_digest' - 'state_after'
         || jsonb_build_object('reference_code', v_reference, 'case_state', v_state, 'replayed', false);
end;
$$;

-- What the map may show this officer: their own jurisdictions, the countries they work in (the API asks the
-- hotspots module for the regions it needs), and district totals from district-only reports, which are never
-- mapped as points. p_everywhere widens the totals to every region of those countries. Counts >= 3 only.
create or replace function public.authority_map_scope(p_officer_id uuid, p_everywhere boolean default false)
returns jsonb language plpgsql stable security invoker set search_path = ''
as $$
declare
  v_scope jsonb;
  v_countries jsonb;
  v_districts jsonb;
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_everywhere is null then raise exception 'invalid_input'; end if;
  select coalesce(jsonb_agg(jsonb_build_object('country', j.country, 'region', j.region)
                            order by j.country, j.region), '[]'::jsonb)
    into v_scope from public.officer_jurisdictions j where j.officer_id = p_officer_id;
  select coalesce(jsonb_agg(distinct j.country), '[]'::jsonb)
    into v_countries from public.officer_jurisdictions j where j.officer_id = p_officer_id;

  select coalesce(jsonb_agg(jsonb_build_object('country', d.country, 'region', d.region,
                                               'district_id', d.district_id, 'report_count', d.report_count)
                            order by d.report_count desc, d.district_id), '[]'::jsonb)
    into v_districts
    from (select r.country, r.region, r.district_id, count(*) as report_count
            from public.reports r
           where r.status = 'received' and r.location_kind = 'district'
             and r.received_at >= now() - interval '30 days'
             and (case when p_everywhere then public.authority_can_view(p_officer_id, r.country)
                       else public.authority_in_jurisdiction(p_officer_id, r.country, r.region) end)
           group by r.country, r.region, r.district_id having count(*) >= 3) d;

  return jsonb_build_object('jurisdictions', v_scope, 'countries', v_countries, 'district_totals', v_districts);
end;
$$;

-- Backend only (service_role). No client policies; least privilege on the new tables. ---------------------
alter table public.officer_jurisdictions enable row level security;
alter table public.authority_actions enable row level security;
revoke all on table public.officer_jurisdictions, public.authority_actions
  from public, anon, authenticated, service_role;
grant select on table public.officer_jurisdictions to service_role;
grant select, insert on table public.authority_actions to service_role;

do $$
declare f text;
begin
  foreach f in array array[
    'authority_require_jurisdiction(uuid)',
    'authority_in_jurisdiction(uuid, text, text)',
    'authority_can_view(uuid, text)',
    'authority_list_cases(uuid, integer, timestamptz, uuid, boolean)',
    'authority_get_case(uuid, uuid)',
    'authority_list_actions(uuid, integer, timestamptz, uuid, uuid)',
    'authority_record_action(uuid, text, uuid, text, text, uuid, text)',
    'authority_map_scope(uuid, boolean)']
  loop
    execute format('revoke all on function public.%s from public, anon, authenticated', f);
    execute format('grant execute on function public.%s to service_role', f);
  end loop;
  execute 'revoke all on function public.authority_actions_append_only() from public, anon, authenticated';
end $$;

commit;
notify pgrst, 'reload schema';
