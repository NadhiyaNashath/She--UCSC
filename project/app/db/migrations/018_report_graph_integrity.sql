-- Apply after 017. Inline report Integrity is primary; the queue is a backup.
begin;

alter table public.report_integrity_checks
  add column graph_result jsonb,
  add column graph_generation_token uuid,
  alter column available_at set default (now() + interval '5 minutes'),
  add constraint report_graph_result_metadata check (
    graph_result is null or (jsonb_typeof(graph_result) = 'object'
      and octet_length(graph_result::text) <= 8000));

create function public.record_report_graph_integrity(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid,
  p_result jsonb, p_flags text[], p_privacy_blocked boolean
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare v_status text;
begin
  if p_result is null or jsonb_typeof(p_result) <> 'object'
    or octet_length(p_result::text) > 8000
    or not (p_result ?& array['passed','request_reanalysis','evidence_quality','reason','reasons'])
    or (p_result - array['passed','request_reanalysis','evidence_quality','reason','reasons']) <> '{}'::jsonb
    or jsonb_typeof(p_result->'passed') is distinct from 'boolean'
    or jsonb_typeof(p_result->'request_reanalysis') is distinct from 'boolean'
    or coalesce(p_result->>'evidence_quality','') not in ('insufficient','limited','sufficient')
    or coalesce(p_result->>'reason','') !~ '^[A-Z_]{1,100}$'
    or jsonb_typeof(p_result->'reasons') is distinct from 'array'
    or p_flags is null or p_privacy_blocked is null then
    raise exception 'invalid_integrity_result';
  end if;
  if jsonb_array_length(p_result->'reasons') > 8 or exists (
    select 1 from jsonb_array_elements(p_result->'reasons') code
    where jsonb_typeof(code) <> 'string' or (code #>> '{}') !~ '^[A-Z_]{1,100}$'
  ) then raise exception 'invalid_integrity_result'; end if;
  if not (p_flags <@ array['possible_duplicate','possible_spam','repeated_characters','repeated_words',
      'repeated_passages','excessive_links','similar_report_burst']::text[]) then
    raise exception 'invalid_integrity_result';
  end if;
  if (p_result->>'passed')::boolean and (
    p_result->>'evidence_quality' <> 'sufficient' or (p_result->>'request_reanalysis')::boolean
    or cardinality(p_flags) <> 0 or p_privacy_blocked
  ) then raise exception 'invalid_integrity_result'; end if;
  -- Same lock order as withdrawal. A new generation or withdrawal wins.
  select status into v_status from public.reports
    where id=p_report_id and country=p_country and region=p_region for update;
  if not found or v_status <> 'received' then return jsonb_build_object('recorded',false); end if;
  perform 1 from public.report_analyses
    where report_id=p_report_id and country=p_country and region=p_region
      and generation_token=p_generation_token and state='completed' for update;
  if not found then return jsonb_build_object('recorded',false); end if;
  insert into public.report_integrity_checks
    (report_id,country,region,state,flags,graph_result,graph_generation_token)
  values (p_report_id,p_country,p_region,
    case when p_privacy_blocked then 'blocked' when (p_result->>'passed')::boolean
      then 'completed' else 'partial' end,p_flags,p_result,p_generation_token)
  on conflict (report_id) do update set
    state=excluded.state, flags=excluded.flags, result=null,
    graph_result=excluded.graph_result, graph_generation_token=excluded.graph_generation_token,
    lease_token=null, lease_expires_at=null, updated_at=now();
  return jsonb_build_object('recorded',true);
end;
$$;

-- A tap-details reanalysis must not retain a marker from an older generation.
create function public.reset_report_graph_integrity() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.state='pending' and new.generation_token is distinct from old.generation_token then
    update public.report_integrity_checks set state='pending', attempts=0,
      available_at=now()+interval '5 minutes', graph_result=null, graph_generation_token=null,
      lease_token=null, lease_expires_at=null, updated_at=now()
      where report_id=new.report_id;
  end if;
  return new;
end;
$$;
create trigger report_analysis_reset_graph_integrity
  after update of generation_token,state on public.report_analyses
  for each row execute function public.reset_report_graph_integrity();

create or replace function public.claim_report_integrity_check() returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare v_job public.report_integrity_checks%rowtype;
begin
  update public.report_integrity_checks set state='failed', lease_token=null,
    lease_expires_at=null, updated_at=now()
    where state='processing' and lease_expires_at<=now() and attempts>=3;
  select c.* into v_job from public.report_integrity_checks c
    join public.reports r on (r.id,r.country,r.region)=(c.report_id,c.country,c.region)
    where r.status='received' and c.graph_result is null and c.attempts<3
      and not exists (select 1 from public.report_analyses a
        where (a.report_id,a.country,a.region)=(c.report_id,c.country,c.region)
          and a.state='pending' and a.updated_at>now()-interval '5 minutes')
      and ((c.state='pending' and c.available_at<=now())
        or (c.state='processing' and c.lease_expires_at<=now()))
    order by c.available_at,c.report_id limit 1 for update of c skip locked;
  if not found then return null; end if;
  update public.report_integrity_checks set state='processing', attempts=attempts+1,
    lease_token=gen_random_uuid(), lease_expires_at=now()+interval '60 seconds', updated_at=now()
    where report_id=v_job.report_id returning * into v_job;
  return jsonb_build_object('report_id',v_job.report_id,'country',v_job.country,'region',v_job.region,
    'lease_token',v_job.lease_token,'attempt',v_job.attempts);
end;
$$;

-- Withdrawal already clears the old result; also discard graph metadata.
create or replace function public.queue_report_integrity_check() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if tg_op='INSERT' and new.status='received' then
    insert into public.report_integrity_checks (report_id,country,region)
      values (new.id,new.country,new.region) on conflict (report_id) do nothing;
  elsif tg_op='UPDATE' and new.status='withdrawn' then
    update public.report_integrity_checks set state='cancelled',flags='{}',result=null,
      graph_result=null,graph_generation_token=null,
      lease_token=null,lease_expires_at=null,updated_at=now() where report_id=new.id;
  end if;
  return new;
end;
$$;
revoke all on function public.record_report_graph_integrity(uuid,text,text,uuid,jsonb,text[],boolean)
  from public,anon,authenticated;
grant execute on function public.record_report_graph_integrity(uuid,text,text,uuid,jsonb,text[],boolean)
  to service_role;
revoke all on function public.reset_report_graph_integrity() from public,anon,authenticated;
commit;
notify pgrst, 'reload schema';
