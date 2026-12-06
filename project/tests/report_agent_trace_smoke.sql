-- Disposable development database only, AFTER 023. All fixture changes roll back.
-- Checks: access is service-role only; a stale generation, a wrong region and any free text are
-- refused; a re-run and a withdrawal clear the trace; deleting the report deletes it.
begin;
do $$
declare
  rid uuid := gen_random_uuid();
  token uuid := gen_random_uuid();
  saved jsonb;
  trace jsonb := '{"steps":[
    {"step":1,"agent":"incident_analysis","kind":"analyse","severity":"unknown","incident_type":"garbage",
     "needs_follow_up":false,"missing":[],"latency_ms":812.5},
    {"step":2,"agent":"integrity","kind":"check","passed":false,"evidence_quality":"insufficient",
     "request_reanalysis":true,"reasons":["MISSING_INFORMATION"],"latency_ms":1.2},
    {"step":3,"agent":"incident_analysis","kind":"revise","severity":"unknown","incident_type":"garbage",
     "needs_follow_up":true,"missing":["time","location"],"latency_ms":700},
    {"step":4,"agent":"integrity","kind":"recheck","passed":false,"evidence_quality":"insufficient",
     "request_reanalysis":false,"reasons":[],"latency_ms":1}],
    "revisions":1,"reanalysis_reason":"ANALYSIS_OMITTED_MISSING_INFORMATION","urgent_revision_skipped":false,
    "evidence_quality":"insufficient","decision":"ask_follow_up","escalate":false,"priority":null,
    "case_reason":null,"integrity_recorded":true}';
begin
  if has_function_privilege('anon', 'public.record_report_agent_trace(uuid,text,text,uuid,jsonb)', 'EXECUTE')
    or has_function_privilege('authenticated', 'public.record_report_agent_trace(uuid,text,text,uuid,jsonb)',
      'EXECUTE') then
    raise exception 'agent_trace_access_not_private';
  end if;
  insert into public.reports (id,reference_code,country,region,source_revision,input_method,
    subject,redacted_source_text,english_text,language,language_source,translation_status)
  values (rid,'AT-'||upper(substr(replace(rid::text,'-',''),1,16)),'lk','western',1,'text',
    'me','Fictional trace fixture.','Fictional trace fixture.','en','detected','not_required');
  insert into public.report_analyses (report_id,country,region,generation_token)
    values (rid,'lk','western',token)
    on conflict on constraint report_analyses_pkey do update set generation_token=excluded.generation_token;

  saved := public.record_report_agent_trace(rid,'lk','western',token,trace);
  if (saved->>'recorded')::boolean then raise exception 'pending_analysis_accepted'; end if;
  update public.report_analyses set state='completed',incident_type='other',severity='low',
    confidence=0.9,summary_en='A fictional incident.' where report_id=rid;
  saved := public.record_report_agent_trace(rid,'lk','other',token,trace);
  if (saved->>'recorded')::boolean then raise exception 'wrong_region_accepted'; end if;
  saved := public.record_report_agent_trace(rid,'lk','western',gen_random_uuid(),trace);
  if (saved->>'recorded')::boolean then raise exception 'stale_generation_accepted'; end if;
  saved := public.record_report_agent_trace(rid,'lk','western',token,trace);
  if not (saved->>'recorded')::boolean
    or not exists (select 1 from public.report_analyses where report_id=rid and agent_trace=trace) then
    raise exception 'agent_trace_not_saved';
  end if;

  begin
    perform public.record_report_agent_trace(rid,'lk','western',token,
      jsonb_set(trace,'{steps,0,incident_type}','"he followed me from the bus stop"'));
    raise exception 'free_text_accepted';
  exception when others then
    if sqlerrm <> 'agent_trace_invalid' then raise; end if;
  end;
  begin
    perform public.record_report_agent_trace(rid,'lk','western',token,
      jsonb_set(trace,'{steps,0,summary}','"x"'));
    raise exception 'unknown_step_field_accepted';
  exception when others then
    if sqlerrm <> 'agent_trace_invalid' then raise; end if;
  end;
  begin
    perform public.record_report_agent_trace(rid,'lk','western',token,jsonb_set(trace,'{revisions}','2'));
    raise exception 'second_revision_accepted';
  exception when others then
    if sqlerrm <> 'agent_trace_invalid' then raise; end if;
  end;

  update public.report_analyses set state='pending',generation_token=gen_random_uuid() where report_id=rid;
  if exists (select 1 from public.report_analyses where report_id=rid and agent_trace is not null) then
    raise exception 'new_generation_kept_trace';
  end if;
  update public.report_analyses set state='completed',generation_token=token where report_id=rid;
  saved := public.record_report_agent_trace(rid,'lk','western',token,trace);
  update public.reports set status='withdrawn',withdrawn_at=now() where id=rid;
  if exists (select 1 from public.report_analyses where report_id=rid and agent_trace is not null) then
    raise exception 'withdrawal_kept_trace';
  end if;
  saved := public.record_report_agent_trace(rid,'lk','western',token,trace);
  if (saved->>'recorded')::boolean then raise exception 'withdrawn_report_accepted'; end if;
  delete from public.reports where id=rid;
  if exists (select 1 from public.report_analyses where report_id=rid) then
    raise exception 'trace_outlived_report';
  end if;
end;
$$;
rollback;
