-- Disposable development database only, AFTER 018; stop workers first.
-- All fixture changes roll back. Existing queued jobs must be absent.
begin;
do $$
declare
  rid uuid := gen_random_uuid();
  token uuid := gen_random_uuid();
  job jsonb;
  saved jsonb;
  outcome jsonb := '{"passed":false,"request_reanalysis":true,"evidence_quality":"insufficient",
    "reason":"HIGH_SEVERITY_WITH_MISSING_INFORMATION","reasons":["MISSING_INFORMATION"]}';
begin
  if has_function_privilege('anon',
      'public.record_report_graph_integrity(uuid,text,text,uuid,jsonb,text[],boolean)','EXECUTE')
    or has_function_privilege('authenticated',
      'public.record_report_graph_integrity(uuid,text,text,uuid,jsonb,text[],boolean)','EXECUTE') then
    raise exception 'graph_result_access_not_private';
  end if;
  insert into public.reports (id,reference_code,country,region,source_revision,input_method,
    subject,redacted_source_text,english_text,language,language_source,translation_status)
  values (rid,'GI-'||upper(substr(replace(rid::text,'-',''),1,16)),'lk','western',1,'text',
    'me','Fictional graph fixture.','Fictional graph fixture.','en','detected','not_required');
  -- Since 019 the report insert already created the pending row: upsert either way.
  insert into public.report_analyses (report_id,country,region,generation_token)
    values (rid,'lk','western',token)
    on conflict on constraint report_analyses_pkey do update set generation_token=excluded.generation_token;
  update public.report_integrity_checks set available_at='-infinity' where report_id=rid;
  job := public.claim_report_integrity_check();
  if job is not null then raise exception 'active_analysis_was_swept'; end if;
  update public.report_analyses set updated_at=now()-interval '6 minutes' where report_id=rid;
  job := public.claim_report_integrity_check();
  if job is null or (job->>'report_id')::uuid <> rid then raise exception 'missed_graph_not_swept'; end if;
  update public.report_analyses set state='completed',incident_type='other',severity='high',
    confidence=0.9,summary_en='A fictional incident.' where report_id=rid;
  saved := public.record_report_graph_integrity(rid,'lk','other',token,outcome,'{}',false);
  if (saved->>'recorded')::boolean then raise exception 'wrong_region_accepted'; end if;
  saved := public.record_report_graph_integrity(rid,'lk','western',gen_random_uuid(),outcome,'{}',false);
  if (saved->>'recorded')::boolean then raise exception 'stale_generation_accepted'; end if;
  saved := public.record_report_graph_integrity(rid,'lk','western',token,outcome,
    array['possible_duplicate'],false);
  if not (saved->>'recorded')::boolean then raise exception 'graph_result_not_saved'; end if;
  if public.finish_report_integrity_check(rid,(job->>'lease_token')::uuid,
    '{"status":"completed","reason":"CHECKED","flags":[],"privacy":{},"duplicates":{},"spam":{}}') then
    raise exception 'sweep_overwrote_graph';
  end if;
  if public.claim_report_integrity_check() is not null then raise exception 'graph_result_was_reswept'; end if;
  if not exists (select 1 from public.report_integrity_checks where report_id=rid
      and flags=array['possible_duplicate'] and graph_result=outcome) then
    raise exception 'graph_flags_not_retained';
  end if;
  update public.report_analyses set state='pending',generation_token=gen_random_uuid() where report_id=rid;
  if not exists (select 1 from public.report_integrity_checks where report_id=rid
      and state='pending' and graph_result is null and graph_generation_token is null and attempts=0) then
    raise exception 'new_generation_not_reset';
  end if;
  update public.reports set status='withdrawn',withdrawn_at=now() where id=rid;
  if not exists (select 1 from public.report_integrity_checks where report_id=rid
      and state='cancelled' and graph_result is null and flags='{}') then
    raise exception 'withdrawal_not_cleared';
  end if;
end;
$$;
rollback;
