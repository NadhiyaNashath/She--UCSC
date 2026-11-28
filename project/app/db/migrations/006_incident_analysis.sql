begin;

create table public.report_analyses (
  report_id uuid primary key,
  country text not null,
  region text not null,
  state text not null default 'pending' check (state in ('pending','completed','failed')),
  generation_token uuid not null default gen_random_uuid(),
  incident_type text check (incident_type in ('verbal_harassment','physical_harassment','stalking',
    'indecent_exposure','sexual_assault','assault','threat','theft','unsafe_environment','other','unknown')),
  severity text check (severity in ('low','medium','high','unknown')),
  confidence numeric(3,2) check (confidence between 0 and 1),
  red_flags text[] not null default '{}'
    check (red_flags <@ array['sexual_violence','weapon','injury','threat_to_life','minor_involved',
      'repeated_offender','in_danger_now']::text[]),
  missing_details text[] not null default '{}'
    check (missing_details <@ array['time','location','offender_description','what_happened','witnesses']::text[]),
  summary_en text check (char_length(summary_en) between 1 and 600),
  needs_human_review boolean not null default true,
  prompt_version text check (char_length(prompt_version) <= 64),
  model_id text check (char_length(model_id) <= 128),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  completed_at timestamptz,
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  check (state <> 'completed' or (incident_type is not null and severity is not null
         and confidence is not null and summary_en is not null))
);

create table public.report_cases (
  id uuid primary key default gen_random_uuid(),
  report_id uuid not null unique,
  country text not null,
  region text not null,
  state text not null default 'open'
    check (state in ('open','in_review','info_requested','confirmed','dismissed')),
  priority text not null check (priority in ('high','standard')),
  reason text not null check (reason in ('high_severity','red_flag','low_confidence','unknown_severity','analysis_failed')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade
);
create index report_cases_queue_idx on public.report_cases (country, region, state, priority, created_at);

-- Start (idempotent): returns the generation token the worker must present to complete.
create or replace function public.start_report_analysis(p_report_id uuid, p_country text, p_region text)
returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text; v_row public.report_analyses%rowtype;
begin
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region;
  if v_status is null then raise exception 'report_not_found'; end if;
  if v_status <> 'received' then raise exception 'report_withdrawn'; end if;
  insert into public.report_analyses (report_id, country, region) values (p_report_id, p_country, p_region)
    on conflict on constraint report_analyses_pkey do nothing;
  select * into v_row from public.report_analyses a where a.report_id = p_report_id;
  return jsonb_build_object('state', v_row.state, 'generation_token', v_row.generation_token);
end;
$$;

-- Complete: refuses withdrawn reports and replays; opens a case when escalating.
create or replace function public.complete_report_analysis(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid,
  p_incident_type text, p_severity text, p_confidence numeric, p_red_flags text[],
  p_missing_details text[], p_summary_en text, p_prompt_version text, p_model_id text,
  p_escalate boolean, p_priority text, p_reason text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text; v_row public.report_analyses%rowtype;
begin
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region for update;
  if not found then raise exception 'report_not_found'; end if;
  if v_status <> 'received' then raise exception 'report_withdrawn'; end if;

  select * into v_row from public.report_analyses a
   where a.report_id = p_report_id and a.generation_token = p_generation_token and a.state = 'pending' for update;
  if not found then raise exception 'analysis_superseded'; end if;

  update public.report_analyses a set state = 'completed', incident_type = p_incident_type,
         severity = p_severity, confidence = p_confidence, red_flags = p_red_flags,
         missing_details = p_missing_details, summary_en = p_summary_en,
         prompt_version = p_prompt_version, model_id = p_model_id, needs_human_review = p_escalate,
         completed_at = now(), updated_at = now()
   where a.report_id = p_report_id;

  if p_escalate then
    insert into public.report_cases (report_id, country, region, priority, reason)
      values (p_report_id, p_country, p_region, p_priority, p_reason)
      on conflict on constraint report_cases_report_id_key do nothing;
  end if;
  return jsonb_build_object('escalated', p_escalate);
end;
$$;

-- Fail: a human still sees the report.
create or replace function public.fail_report_analysis(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text;
begin
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region for update;
  if not found then raise exception 'report_not_found'; end if;
  if v_status <> 'received' then raise exception 'report_withdrawn'; end if;
  update public.report_analyses a set state = 'failed', needs_human_review = true,
         completed_at = now(), updated_at = now()
   where a.report_id = p_report_id and a.generation_token = p_generation_token and a.state = 'pending';
  if not found then raise exception 'analysis_superseded'; end if;
  insert into public.report_cases (report_id, country, region, priority, reason)
    values (p_report_id, p_country, p_region, 'standard', 'analysis_failed')
    on conflict on constraint report_cases_report_id_key do nothing;
  return jsonb_build_object('escalated', true);
end;
$$;

-- Officer-safe summary: no raw text, no owner, no identity, no coordinates.
create view public.officer_case_summaries with (security_invoker = true) as
  select c.id as case_id, c.state, c.priority, c.reason, c.created_at,
         r.reference_code, r.country, r.region, r.time_period, r.location_kind, r.district_id,
         r.subject, a.incident_type, a.severity, a.confidence, a.red_flags, a.missing_details, a.summary_en
  from public.report_cases c
  join public.reports r on r.id = c.report_id and r.status = 'received'
  left join public.report_analyses a on a.report_id = c.report_id;

do $$
declare t text; f record;
begin
  foreach t in array array['report_analyses','report_cases'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('revoke all on table public.%I from public, anon, authenticated', t);
    execute format('grant select, insert, update, delete on table public.%I to service_role', t);
  end loop;
  revoke all on public.officer_case_summaries from public, anon, authenticated;
  grant select on public.officer_case_summaries to service_role;
  for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public' and p.proname in ('start_report_analysis','complete_report_analysis','fail_report_analysis')
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    execute format('grant execute on function %s to service_role', f.sig);
  end loop;
end $$;

commit;
notify pgrst, 'reload schema';