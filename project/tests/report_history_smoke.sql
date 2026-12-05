-- Development database only, after 011. Fictional fixtures roll back.
begin;
do $$
declare
  a uuid := gen_random_uuid(); b uuid := gen_random_uuid(); c uuid := gen_random_uuid();
  owner_a text := replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
  owner_b text := replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
  page jsonb; next_page jsonb; boundary uuid; boundary_time timestamptz;
begin
  if has_function_privilege('anon', 'public.list_owned_reports(text,integer,timestamptz,uuid)', 'EXECUTE')
    or has_function_privilege('authenticated', 'public.list_owned_reports(text,integer,timestamptz,uuid)', 'EXECUTE') then
    raise exception 'history_function_not_private';
  end if;
  insert into public.reports (id,reference_code,country,region,source_revision,input_method,
    subject,redacted_source_text,english_text,language,language_source,translation_status,received_at)
  select id,'HT-'||upper(substr(replace(id::text,'-',''),1,16)),'lk','western',1,'text',
    'me','Fictional report.','Fictional report.','en','detected','not_required','2026-11-28T10:00:00Z'::timestamptz
  from unnest(array[a,b,c]) as fixture(id);
  insert into public.report_owners(report_id,owner_hash,country,region)
  values(a,owner_a,'lk','western'),(b,owner_a,'lk','western'),(c,owner_b,'lk','western');
  page := public.list_owned_reports(owner_a,2);
  if jsonb_array_length(page->'items') <> 2 or page::text like '%'||c::text||'%' then
    raise exception 'owner_history_isolation_failed';
  end if;
  if (page->'items'->0->>'report_id')::uuid < (page->'items'->1->>'report_id')::uuid then
    raise exception 'history_tie_order_failed';
  end if;
  boundary := (page->'items'->0->>'report_id')::uuid;
  boundary_time := (page->'items'->0->>'received_at')::timestamptz;
  next_page := public.list_owned_reports(owner_a,2,boundary_time,boundary);
  if jsonb_array_length(next_page->'items') <> 1
    or next_page->'items'->0->>'report_id' = boundary::text then
    raise exception 'history_cursor_failed';
  end if;
  -- Since 019 the report insert already created the pending row: upsert either way.
  insert into public.report_analyses(report_id,country,region,state,incident_type,severity,confidence,summary_en)
  values(a,'lk','western','completed','other','high',0.9,'Fictional summary.')
  on conflict on constraint report_analyses_pkey do update set state=excluded.state,
    incident_type=excluded.incident_type,severity=excluded.severity,confidence=excluded.confidence,
    summary_en=excluded.summary_en;
  insert into public.report_cases(report_id,country,region,priority,reason)
  values(a,'lk','western','high','high_severity');
  page := public.list_owned_reports(owner_a,2);
  if not exists(select 1 from jsonb_array_elements(page->'items') x
    where x->>'report_id'=a::text and x->>'status'='escalated' and x->>'severity'='high') then
    raise exception 'stored_severity_and_escalation_missing';
  end if;
  update public.report_cases set state='in_review' where report_id=a;
  update public.report_analyses set severity='unknown' where report_id=a;
  page := public.list_owned_reports(owner_a,2);
  if not exists(select 1 from jsonb_array_elements(page->'items') x
    where x->>'report_id'=a::text and x->>'status'='in_review' and x->>'severity' is null) then
    raise exception 'case_status_or_unknown_severity_incorrect';
  end if;
  update public.report_analyses set state='pending',severity='high' where report_id=a;
  page := public.list_owned_reports(owner_a,2);
  if exists(select 1 from jsonb_array_elements(page->'items') x
    where x->>'report_id'=a::text and x->>'severity' is not null) then
    raise exception 'incomplete_analysis_severity_exposed';
  end if;
  update public.reports set status='withdrawn',withdrawn_at=now() where id=a;
  page := public.list_owned_reports(owner_a,2);
  if not exists(select 1 from jsonb_array_elements(page->'items') x
    where x->>'report_id'=a::text and x->>'status'='withdrawn') then
    raise exception 'withdrawn_history_missing';
  end if;
  delete from public.reports where id=a;
  page := public.list_owned_reports(owner_a,2);
  if jsonb_array_length(page->'items') <> 1 or page::text like '%'||a::text||'%' then
    raise exception 'deleted_report_still_in_history';
  end if;
  if public.list_owned_reports(repeat('0',64),2) <> '{"items":[]}'::jsonb then
    raise exception 'empty_owner_history_failed';
  end if;
end;
$$;
rollback;
