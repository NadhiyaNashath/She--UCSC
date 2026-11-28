-- Run on a development database after 010. All fixture writes roll back.
begin;
create function pg_temp.context_fixture(c jsonb) returns uuid language plpgsql as $$
declare d uuid := gen_random_uuid(); o uuid := gen_random_uuid(); claim jsonb; prepared jsonb;
begin
  claim := public.accept_prepare_operation(repeat('a',64),'lk','western',d,o,1,60);
  prepared := public.publish_report_preparation_with_context(repeat('a',64),'lk','western',d,o,
    (claim->>'generation')::bigint,(claim->>'lease_token')::uuid,1,'text',
    'Fictional incident.','Fictional incident.','en','detected','not_required',
    null,null,null,null,null,null,1800,c);
  return (prepared->>'preparation_id')::uuid;
end;
$$;
do $$
declare
  p uuid; k uuid; result jsonb; again jsonb; r uuid;
  ref text := 'FU-' || upper(substr(replace(gen_random_uuid()::text,'-',''),1,16));
begin
  p := pg_temp.context_fixture('{"status":"assessed","clock_time":"17:30","period":"evening","street_lighting":null}');
  result := public.create_report_with_context(repeat('a',64),'lk','western',p,gen_random_uuid(),repeat('b',64),
    1,'me','night',null,null,null,false,'v1','en',null,ref,null);
  r := (result->>'report_id')::uuid;
  if not exists (select 1 from public.reports where id=r and incident_clock_time=time '17:30' and time_period='evening')
    or not exists (select 1 from public.report_context_details where report_id=r and not lighting_required) then
    raise exception 'exact_time_did_not_override_period';
  end if;
  delete from public.reports where id=r;
  if exists (select 1 from public.report_context_details where report_id=r) then raise exception 'context_not_deleted'; end if;

  p := pg_temp.context_fixture('{"status":"assessed","clock_time":null,"period":"night","street_lighting":null}');
  k := gen_random_uuid();
  begin
    perform public.create_report_with_context(repeat('a',64),'lk','western',p,k,repeat('c',64),
      1,'me','unknown',null,null,null,false,'v1','en',null,ref,null);
    raise exception 'missing_lighting_was_accepted';
  exception when others then
    if sqlerrm <> 'follow_up_required' then raise; end if;
  end;
  result := public.create_report_with_context(repeat('a',64),'lk','western',p,k,repeat('d',64),
    1,'me','unknown',null,null,null,false,'v1','en',null,ref,'dim');
  r := (result->>'report_id')::uuid;
  if not exists (select 1 from public.report_context_details where report_id=r and lighting_required
    and street_lighting='dim' and lighting_source='answer') then raise exception 'answer_not_saved'; end if;
  again := public.create_report_with_context(repeat('a',64),'lk','western',p,k,repeat('d',64),
    1,'me','unknown',null,null,null,false,'v1','en',null,ref,'dim');
  if (again->>'created')::boolean or again->>'report_id' <> r::text then raise exception 'replay_not_idempotent'; end if;
  delete from public.reports where id=r;

  p := pg_temp.context_fixture('{"status":"unavailable","clock_time":null,"period":null,"street_lighting":null}');
  begin
    perform public.create_report_with_context(repeat('a',64),'lk','western',p,gen_random_uuid(),repeat('e',64),
      1,'me','unknown',null,null,null,false,'v1','en',null,ref,null);
    raise exception 'missing_time_was_accepted';
  exception when others then
    if sqlerrm <> 'follow_up_required' then raise; end if;
  end;
  result := public.create_report_with_context(repeat('a',64),'lk','western',p,gen_random_uuid(),repeat('f',64),
    1,'me','afternoon',null,null,null,false,'v1','en',null,ref,null);
  if not (result->>'created')::boolean then raise exception 'manual_daytime_answer_failed'; end if;
end;
$$;
rollback;
