-- Recurring area/type patterns, not offender identification or official police files.
-- Apply after 024. No raw narrative, identity, owner hash or fine coordinates are copied.
begin;

create table public.incident_pattern_policy (
  singleton boolean primary key default true check (singleton),
  version text not null default 'recurrence-v1',
  window_days integer not null default 30 check (window_days between 7 and 90),
  minimum_events integer not null default 3 check (minimum_events between 3 and 20),
  minimum_dates integer not null default 2 check (minimum_dates between 2 and 20),
  timezone text not null default 'Asia/Colombo',
  check (minimum_dates <= minimum_events)
);
insert into public.incident_pattern_policy default values;

create table public.incident_patterns (
  id uuid primary key default gen_random_uuid(),
  reference_code text not null unique default ('RP-' || upper(substr(replace(gen_random_uuid()::text,'-',''),1,16))),
  country text not null, region text not null, grid_id text not null,
  incident_type text not null,
  latitude double precision not null check (latitude between -90 and 90),
  longitude double precision not null check (longitude between -180 and 180),
  event_count integer not null default 0, report_count integer not null default 0,
  date_count integer not null default 0, first_date date, last_date date,
  qualifies boolean not null default false, signature text not null default '',
  evaluated_on date, policy_version text not null,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now(),
  unique (country, region, grid_id, incident_type)
);
create table public.incident_pattern_reports (
  pattern_id uuid not null references public.incident_patterns(id) on delete cascade,
  report_id uuid not null references public.reports(id) on delete cascade,
  excluded boolean not null default false,
  -- Officers can split a conservative bucket or link reports to the same event.
  event_override uuid,
  primary key (pattern_id, report_id)
);
create index incident_pattern_reports_report_idx on public.incident_pattern_reports(report_id);
create table public.incident_pattern_cases (
  id uuid primary key default gen_random_uuid(),
  pattern_id uuid not null unique references public.incident_patterns(id) on delete cascade,
  status text not null default 'awaiting_review'
    check (status in ('awaiting_review','info_requested','confirmed','dismissed','closed')),
  priority text not null default 'standard' check (priority in ('standard','high')),
  confirmed_signature text,
  created_at timestamptz not null default now(), updated_at timestamptz not null default now()
);
create table public.incident_pattern_actions (
  id uuid primary key default gen_random_uuid(),
  pattern_id uuid not null references public.incident_patterns(id) on delete cascade,
  officer_id uuid not null,
  action text not null check (action in ('confirm','dismiss','request_info','close','reopen',
                                        'exclude_report','restore_report','same_event','separate_event','raise_priority')),
  reason text not null check (char_length(reason) between 1 and 1000),
  -- Deleting a linked report purges its report-specific action records too.
  report_id uuid references public.reports(id) on delete cascade,
  target_report_id uuid references public.reports(id) on delete cascade,
  idempotency_key uuid not null, payload_digest text not null,
  evidence_signature text not null, policy_version text not null, event_count integer not null,
  recorded_at timestamptz not null default now(),
  unique (officer_id, idempotency_key)
);
create trigger incident_pattern_actions_append_only before update or delete on public.incident_pattern_actions
  for each row execute function public.authority_actions_append_only();

-- A scope is the unit of durable work. The queue row is locked for the entire
-- reconciliation RPC, so crashes roll back and no lease can finish stale work.
create table public.incident_pattern_jobs (
  country text not null, region text not null, grid_id text not null,
  attempts integer not null default 0, available_at timestamptz not null default now(),
  failed boolean not null default false,
  primary key (country, region, grid_id)
);
create index reports_recurrence_scope_idx on public.reports(country, region, grid_id, incident_date)
  where status = 'received' and location_kind = 'coarse_point';

create function public.enqueue_incident_pattern(p_country text, p_region text, p_grid text) returns void
language sql security definer set search_path = '' as $$
  insert into public.incident_pattern_jobs(country, region, grid_id)
    select p_country, p_region, p_grid where p_grid is not null
  on conflict (country, region, grid_id) do update set attempts=0, failed=false, available_at=now();
$$;

create function public.queue_incident_pattern_change() returns trigger
language plpgsql security definer set search_path = '' as $$
declare r public.reports%rowtype;
begin
  if tg_table_name = 'reports' then
    if tg_op <> 'INSERT' then
      perform public.enqueue_incident_pattern(old.country, old.region, old.grid_id);
    end if;
    if tg_op <> 'DELETE' then
      perform public.enqueue_incident_pattern(new.country, new.region, new.grid_id);
    end if;
  else
    select * into r from public.reports where id = case when tg_op='DELETE' then old.report_id else new.report_id end;
    if found then perform public.enqueue_incident_pattern(r.country, r.region, r.grid_id); end if;
  end if;
  return null;
end;
$$;
create trigger reports_queue_recurrence after insert or update or delete on public.reports
  for each row execute function public.queue_incident_pattern_change();
create trigger analyses_queue_recurrence after insert or update or delete on public.report_analyses
  for each row execute function public.queue_incident_pattern_change();
create trigger integrity_queue_recurrence after insert or update or delete on public.report_integrity_checks
  for each row execute function public.queue_incident_pattern_change();
create trigger cases_queue_recurrence after insert or update or delete on public.report_cases
  for each row execute function public.queue_incident_pattern_change();

-- Re-evaluated against LIVE rows on every read and decision. Pending/failed
-- Integrity is not a pass, and officer pattern confirmation never clears flags.
create function public.incident_pattern_members(p_pattern uuid)
returns table(report_id uuid, reference_code text, incident_date date, time_period text,
  severity text, summary text, case_id uuid, eligible boolean, event_key text, generation uuid)
language sql stable security invoker set search_path = '' as $$
  select r.id, r.reference_code, r.incident_date, r.time_period, a.severity, a.summary_en, c.id,
    (not l.excluded and r.status='received' and a.state='completed'
      and a.incident_type=p.incident_type and r.location_kind='coarse_point' and r.grid_id=p.grid_id
      and r.country=p.country and r.region=p.region
      and i.state='completed' and cardinality(i.flags)=0 and (c.id is null or c.state='confirmed')
      and r.incident_date between (timezone(pol.timezone,now())::date-pol.window_days+1)
                                and timezone(pol.timezone,now())::date),
    coalesce('manual:'||l.event_override::text, r.incident_date::text || ':' || r.time_period), a.generation_token
  from public.incident_pattern_reports l
  join public.incident_patterns p on p.id=l.pattern_id
  join public.reports r on r.id=l.report_id
  join public.report_analyses a on a.report_id=r.id
  left join public.report_integrity_checks i on i.report_id=r.id
  left join public.report_cases c on c.report_id=r.id
  cross join public.incident_pattern_policy pol
  where l.pattern_id=p_pattern and r.status='received';
$$;

create function public.incident_pattern_event_keys(p_pattern uuid)
returns table(report_id uuid,event_key text)
language sql stable security invoker set search_path = '' as $$
  with members as (select * from public.incident_pattern_members(p_pattern))
  select m.report_id,case when m.eligible is true and m.event_key not like 'manual:%'
    and exists(select 1 from members u where u.eligible is true and u.incident_date=m.incident_date and u.time_period='unknown')
    then m.incident_date::text else m.event_key end from members m;
$$;

create function public.refresh_incident_pattern_scope(p_country text,p_region text,p_grid text) returns void
language plpgsql security invoker set search_path = '' as $$
declare pol public.incident_pattern_policy%rowtype; p public.incident_patterns%rowtype;
  cnt integer; events integer; days integer; first_day date; last_day date; sig text; v_qualifies boolean;
begin
  -- Also serializes officer actions with workers for this scope.
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_country||':'||p_region||':'||p_grid,0));
  select * into strict pol from public.incident_pattern_policy;
  insert into public.incident_patterns(country,region,grid_id,incident_type,latitude,longitude,policy_version)
    select r.country,r.region,r.grid_id,a.incident_type,min(r.centroid_latitude),min(r.centroid_longitude),pol.version
      from public.reports r join public.report_analyses a on a.report_id=r.id
     where r.country=p_country and r.region=p_region and r.grid_id=p_grid and r.status='received'
       and r.location_kind='coarse_point' and a.state='completed'
       and a.incident_type not in ('unknown','other','garbage')
       and r.incident_date between (timezone(pol.timezone,now())::date-pol.window_days+1) and timezone(pol.timezone,now())::date
     group by r.country,r.region,r.grid_id,a.incident_type
  on conflict (country,region,grid_id,incident_type) do nothing;
  for p in select * from public.incident_patterns where country=p_country and region=p_region and grid_id=p_grid for update loop
    insert into public.incident_pattern_reports(pattern_id,report_id)
      select p.id,r.id from public.reports r join public.report_analyses a on a.report_id=r.id
       where r.country=p.country and r.region=p.region and r.grid_id=p.grid_id and r.status='received'
         and a.state='completed' and a.incident_type=p.incident_type
         and r.incident_date between (timezone(pol.timezone,now())::date-pol.window_days+1) and timezone(pol.timezone,now())::date
    on conflict do nothing;
    -- Unknown period reports on a date must not create an extra event next to
    -- known periods: conservatively treat the entire date as one event.
    with buckets as (select m.*,e.event_key as bucket from public.incident_pattern_members(p.id) m
      join public.incident_pattern_event_keys(p.id) e on e.report_id=m.report_id where m.eligible is true)
    select count(*),count(distinct bucket),count(distinct incident_date),min(incident_date),max(incident_date),
      encode(sha256(convert_to(pol.version||':'||pol.window_days||':'||pol.minimum_events||':'||pol.minimum_dates||':'||
          coalesce(string_agg(report_id::text||':'||generation::text||':'||bucket,',' order by report_id),''),'UTF8')),'hex')
      into cnt,events,days,first_day,last_day,sig from buckets;
    v_qualifies := events>=pol.minimum_events and days>=pol.minimum_dates;
    update public.incident_patterns set report_count=cnt,event_count=events,date_count=days,
      first_date=first_day,last_date=last_day,signature=sig,qualifies=v_qualifies,
      evaluated_on=timezone(pol.timezone,now())::date,policy_version=pol.version,updated_at=now() where id=p.id;
    if v_qualifies then
      insert into public.incident_pattern_cases(pattern_id) values(p.id) on conflict do nothing;
    end if;
    -- New evidence or its removal needs a fresh review before public display.
    if sig<>p.signature then
      update public.incident_pattern_cases set status='awaiting_review',confirmed_signature=null,updated_at=now()
        where pattern_id=p.id;
    end if;
  end loop;
end;
$$;

create function public.process_incident_pattern_job() returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare j public.incident_pattern_jobs%rowtype;
begin
  select * into j from public.incident_pattern_jobs where not failed and available_at<=now()
    order by available_at,country,region,grid_id limit 1 for update skip locked;
  if not found then return jsonb_build_object('processed',false); end if;
  begin
    perform public.refresh_incident_pattern_scope(j.country,j.region,j.grid_id);
    delete from public.incident_pattern_jobs where (country,region,grid_id)=(j.country,j.region,j.grid_id);
    return jsonb_build_object('processed',true,'failed',false);
  exception when others then
    update public.incident_pattern_jobs set attempts=attempts+1,failed=attempts+1>=5,
      available_at=now()+interval '60 seconds' where (country,region,grid_id)=(j.country,j.region,j.grid_id);
    return jsonb_build_object('processed',true,'failed',true);
  end;
end;
$$;

create function public.sweep_incident_patterns() returns void
language sql security invoker set search_path = '' as $$
  insert into public.incident_pattern_jobs(country,region,grid_id)
    select distinct p.country,p.region,p.grid_id from public.incident_patterns p cross join public.incident_pattern_policy pol
    where p.evaluated_on<timezone(pol.timezone,now())::date or p.policy_version<>pol.version
  on conflict do nothing;
$$;

-- Returns summaries only. Identity remains available solely through the
-- existing per-report case API under its current consent/jurisdiction rules.
create function public.authority_incident_patterns(p_officer_id uuid,p_limit integer default 50,
  p_after_updated timestamptz default null,p_after_id uuid default null)
returns jsonb language plpgsql stable security invoker set search_path = '' as $$
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_limit is null or p_limit not between 1 and 101 or (p_after_updated is null)<>(p_after_id is null) then raise exception 'invalid_input'; end if;
  return jsonb_build_object('items',coalesce((select jsonb_agg(x.item order by x.updated_at desc,x.id desc) from (
    select jsonb_build_object('id',p.id,'reference_code',p.reference_code,'country',p.country,'region',p.region,
      'grid_id',p.grid_id,'incident_type',p.incident_type,'event_count',p.event_count,'report_count',p.report_count,
      'date_count',p.date_count,'first_date',p.first_date,'last_date',p.last_date,'status',c.status,'priority',c.priority,
      'qualifies',p.qualifies,'signature',p.signature,'updated_at',p.updated_at) item,p.updated_at,p.id
    from public.incident_patterns p join public.incident_pattern_cases c on c.pattern_id=p.id
    where public.authority_in_jurisdiction(p_officer_id,p.country,p.region)
      and (p_after_updated is null or (p.updated_at,p.id)<(p_after_updated,p_after_id))
    order by p.updated_at desc,p.id desc limit p_limit) x),'[]'::jsonb));
end;
$$;

create function public.authority_incident_pattern(p_officer_id uuid,p_pattern uuid,p_limit integer default 51,
  p_after_date date default null,p_after_id uuid default null) returns jsonb
language plpgsql stable security invoker set search_path = '' as $$
declare p public.incident_patterns%rowtype; result jsonb;
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_limit is null or p_limit not between 1 and 101 or (p_after_date is null)<>(p_after_id is null) then raise exception 'invalid_input'; end if;
  select * into p from public.incident_patterns where id=p_pattern;
  if not found or not public.authority_in_jurisdiction(p_officer_id,p.country,p.region) then raise exception 'case_not_found'; end if;
  -- Detail is not constrained by queue pagination.
  select jsonb_build_object('id',p.id,'reference_code',p.reference_code,'country',p.country,'region',p.region,
    'grid_id',p.grid_id,'incident_type',p.incident_type,'event_count',p.event_count,'report_count',p.report_count,
    'date_count',p.date_count,'first_date',p.first_date,'last_date',p.last_date,'status',c.status,'priority',c.priority,
    'qualifies',p.qualifies,'signature',p.signature,'updated_at',p.updated_at) into result
    from public.incident_pattern_cases c where c.pattern_id=p.id;
  if result is null then raise exception 'case_not_found'; end if;
  return result || jsonb_build_object('reports',coalesce((select jsonb_agg(jsonb_build_object(
    'report_id',m.report_id,'reference_code',m.reference_code,'incident_date',m.incident_date,'time_period',m.time_period,
    'severity',m.severity,'summary',m.summary,'case_id',m.case_id,'eligible',coalesce(m.eligible,false),'event_key',e.event_key,
    'excluded',l.excluded) order by coalesce(m.incident_date,date '0001-01-01'),m.report_id)
    from (select * from public.incident_pattern_members(p.id) m
      where p_after_date is null or (coalesce(m.incident_date,date '0001-01-01'),m.report_id)>(p_after_date,p_after_id)
      order by coalesce(m.incident_date,date '0001-01-01'),m.report_id limit p_limit) m
      join public.incident_pattern_event_keys(p.id) e on e.report_id=m.report_id
      join public.incident_pattern_reports l on l.pattern_id=p.id and l.report_id=m.report_id),'[]'::jsonb),
    'actions',coalesce((select jsonb_agg(x.item order by x.recorded_at desc) from (
      select jsonb_build_object('action',a.action,'reason',a.reason,'recorded_at',a.recorded_at) item,a.recorded_at
      from public.incident_pattern_actions a where a.pattern_id=p.id order by a.recorded_at desc limit 100) x),'[]'::jsonb));
end;
$$;

create function public.authority_act_incident_pattern(p_officer_id uuid,p_pattern uuid,p_action text,p_reason text,
  p_signature text,p_key uuid,p_report uuid default null,p_target uuid default null) returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare p public.incident_patterns%rowtype; digest text; previous public.incident_pattern_actions%rowtype;
begin
  perform public.authority_require_jurisdiction(p_officer_id);
  if p_reason is null or char_length(btrim(p_reason)) not between 1 and 1000 or p_key is null then raise exception 'invalid_input'; end if;
  select * into p from public.incident_patterns where id=p_pattern;
  if not found or not public.authority_in_jurisdiction(p_officer_id,p.country,p.region) then raise exception 'case_not_found'; end if;
  -- Queue first, then scope: same lock order as worker and trigger writers.
  perform public.enqueue_incident_pattern(p.country,p.region,p.grid_id);
  perform public.refresh_incident_pattern_scope(p.country,p.region,p.grid_id);
  digest:=encode(sha256(convert_to(jsonb_build_array(p_pattern,p_action,btrim(p_reason),p_signature,p_report,p_target)::text,'UTF8')),'hex');
  perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(p_officer_id::text||p_key::text,0));
  select * into previous from public.incident_pattern_actions where officer_id=p_officer_id and idempotency_key=p_key;
  if found then
    if previous.payload_digest<>digest then raise exception 'idempotency_conflict'; end if;
    delete from public.incident_pattern_jobs where (country,region,grid_id)=(p.country,p.region,p.grid_id);
    return public.authority_incident_pattern(p_officer_id,p.id);
  end if;
  select * into p from public.incident_patterns where id=p_pattern;
  if p_signature is distinct from p.signature then raise exception 'pattern_changed'; end if;
  if not exists(select 1 from public.incident_pattern_cases where pattern_id=p.id) then raise exception 'case_not_found'; end if;
  if p_action in ('exclude_report','restore_report','same_event','separate_event') then
    if p_report is null or not exists(select 1 from public.incident_pattern_reports where pattern_id=p.id and report_id=p_report) then raise exception 'invalid_input'; end if;
    if p_action='same_event' and (p_target is null or p_target=p_report or not exists(
      select 1 from public.incident_pattern_reports l join public.reports r on r.id=l.report_id
      where l.pattern_id=p.id and l.report_id=p_target and r.incident_date=(select incident_date from public.reports where id=p_report))) then raise exception 'invalid_input'; end if;
    if p_action in ('exclude_report','restore_report') then
      update public.incident_pattern_reports set excluded=p_action='exclude_report' where pattern_id=p.id and report_id=p_report;
    elsif p_action='separate_event' then
      update public.incident_pattern_reports set event_override=p_report where pattern_id=p.id and report_id=p_report;
    else
      -- Materialize both buckets so the target and all its same-event links
      -- remain together, including transitive merges.
      update public.incident_pattern_reports set event_override=p_target where pattern_id=p.id and report_id in (
        select report_id from public.incident_pattern_event_keys(p.id) where event_key in (
          select event_key from public.incident_pattern_event_keys(p.id) where report_id in (p_report,p_target)));
    end if;
    perform public.refresh_incident_pattern_scope(p.country,p.region,p.grid_id);
  elsif p_action='confirm' then
    if not p.qualifies then raise exception 'threshold_not_met'; end if;
    update public.incident_pattern_cases set status='confirmed',confirmed_signature=p.signature,updated_at=now() where pattern_id=p.id;
  elsif p_action='raise_priority' then
    update public.incident_pattern_cases set priority='high',updated_at=now() where pattern_id=p.id;
  elsif p_action in ('dismiss','request_info','close','reopen') then
    update public.incident_pattern_cases set status=case p_action when 'dismiss' then 'dismissed'
      when 'request_info' then 'info_requested' when 'close' then 'closed' else 'awaiting_review' end,
      confirmed_signature=null,updated_at=now() where pattern_id=p.id;
  else raise exception 'invalid_input'; end if;
  insert into public.incident_pattern_actions(pattern_id,officer_id,action,reason,report_id,target_report_id,
    idempotency_key,payload_digest,evidence_signature,policy_version,event_count)
    values(p.id,p_officer_id,p_action,btrim(p_reason),p_report,p_target,p_key,digest,p.signature,p.policy_version,p.event_count);
  delete from public.incident_pattern_jobs where (country,region,grid_id)=(p.country,p.region,p.grid_id);
  return public.authority_incident_pattern(p_officer_id,p.id);
end;
$$;

create function public.public_incident_patterns(p_country text,p_region text default null) returns jsonb
language sql stable security invoker set search_path = '' as $$
  -- No report IDs, case IDs, exact dates, counts, summaries or identities.
  select jsonb_build_object('items',coalesce(jsonb_agg(x.item),'[]'::jsonb)) from (
    select jsonb_build_object('id',p.id,'country',p.country,'region',p.region,'grid_id',p.grid_id,
      'incident_type',p.incident_type,'latitude',p.latitude,'longitude',p.longitude,'window_days',pol.window_days) item
    from public.incident_patterns p join public.incident_pattern_cases c on c.pattern_id=p.id
      cross join public.incident_pattern_policy pol
    where p.country=p_country and (p_region is null or p.region=p_region) and p.qualifies
      and c.status='confirmed' and c.confirmed_signature=p.signature and p.policy_version=pol.version
      and p.evaluated_on=timezone(pol.timezone,now())::date
      and not exists(select 1 from public.incident_pattern_jobs j where (j.country,j.region,j.grid_id)=(p.country,p.region,p.grid_id))
    order by p.updated_at desc,p.id limit 100
  ) x;
$$;

-- A policy change immediately suppresses public output until recomputation.
create function public.incident_pattern_policy_changed() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.incident_pattern_jobs(country,region,grid_id)
    select distinct country,region,grid_id from public.incident_patterns
    on conflict (country,region,grid_id) do update set attempts=0,failed=false,available_at=now();
  return new;
end;
$$;
create trigger policy_queue_recurrence after update on public.incident_pattern_policy
  for each row execute function public.incident_pattern_policy_changed();

-- Backfill only work references. Worker classifies no new text and never
-- changes individual analysis, integrity flags, consent or case priority.
insert into public.incident_pattern_jobs(country,region,grid_id)
  select distinct country,region,grid_id from public.reports
  where status='received' and location_kind='coarse_point' and grid_id is not null on conflict do nothing;

do $$ declare t text; f record; begin
  foreach t in array array['incident_pattern_policy','incident_patterns','incident_pattern_reports',
    'incident_pattern_cases','incident_pattern_actions','incident_pattern_jobs'] loop
    execute format('alter table public.%I enable row level security',t);
    execute format('revoke all on public.%I from public, anon, authenticated',t);
    execute format('grant select,insert,update,delete on public.%I to service_role',t);
  end loop;
  for f in select p.oid::regprocedure sig from pg_proc p join pg_namespace n on n.oid=p.pronamespace
    where n.nspname='public' and (p.proname like '%incident_pattern%' or p.proname='queue_incident_pattern_change') loop
    execute format('revoke all on function %s from public,anon,authenticated',f.sig);
    execute format('grant execute on function %s to service_role',f.sig);
  end loop;
end $$;
commit;
