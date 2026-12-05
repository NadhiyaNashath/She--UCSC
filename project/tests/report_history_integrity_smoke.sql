-- Development database only, after 019. All fictional fixtures roll back.
begin;
do $$
declare
  own_report uuid := gen_random_uuid();
  other_report uuid := gen_random_uuid();
  owner_a text := replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
  owner_b text := replace(gen_random_uuid()::text||gen_random_uuid()::text,'-','');
  page jsonb;
  entry jsonb;
begin
  insert into public.reports (id,reference_code,country,region,source_revision,input_method,
    subject,redacted_source_text,english_text,language,language_source,translation_status)
  select id,'HI-'||substr(replace(id::text,'-',''),1,16),'lk','western',1,'text',
    'me','Fictional privacy fixture.','Fictional privacy fixture.','en','detected','not_required'
    from unnest(array[own_report,other_report]) fixture(id);
  insert into public.report_owners(report_id,owner_hash,country,region)
    values(own_report,owner_a,'lk','western'),(other_report,owner_b,'lk','western');
  page := public.list_owned_reports(owner_a,2);
  entry := page->'items'->0;
  if jsonb_array_length(page->'items') <> 1 or entry->>'report_id' <> own_report::text
    or entry->>'integrity_status' is distinct from 'under_review' then
    raise exception 'initial_integrity_status_or_owner_scope_incorrect';
  end if;
  update public.report_integrity_checks set state='completed',flags=array['possible_duplicate']
    where report_id=own_report;
  page := public.list_owned_reports(owner_a,2);
  entry := page->'items'->0;
  if entry->>'integrity_status' is distinct from 'possible_duplicate'
    or entry ?| array['flags','graph_result','duplicate_report_id','duplicates','reporter_id']
    or page::text like '%'||other_report::text||'%' then
    raise exception 'duplicate_notice_leaks_details_or_missing';
  end if;
  update public.report_integrity_checks set flags='{}' where report_id=own_report;
  page := public.list_owned_reports(owner_a,2);
  if page->'items'->0->>'integrity_status' is not null then
    raise exception 'completed_checks_must_not_claim_review';
  end if;
  update public.report_integrity_checks set flags=array['possible_duplicate'],
    graph_result='{"reasons":["MISSING_INFORMATION"]}' where report_id=own_report;
  page := public.list_owned_reports(owner_a,2);
  if page->'items'->0->>'integrity_status' is distinct from 'needs_more_information' then
    raise exception 'confirmed_gap_does_not_take_precedence';
  end if;
  update public.report_integrity_checks set graph_result=null where report_id=own_report;
  insert into public.report_cases(report_id,country,region,state,priority,reason)
    values(own_report,'lk','western','info_requested','standard','low_confidence');
  page := public.list_owned_reports(owner_a,2);
  if page->'items'->0->>'integrity_status' is distinct from 'needs_more_information' then
    raise exception 'officer_information_request_missing';
  end if;
  update public.report_cases set state='confirmed' where report_id=own_report;
  page := public.list_owned_reports(owner_a,2);
  if page->'items'->0->>'integrity_status' is not null then
    raise exception 'closed_case_has_stale_notice';
  end if;
  update public.report_cases set state='open' where report_id=own_report;
  update public.reports set status='withdrawn',withdrawn_at=now() where id=own_report;
  page := public.list_owned_reports(owner_a,2);
  if page->'items'->0->>'integrity_status' is not null then
    raise exception 'withdrawn_report_has_stale_notice';
  end if;
end;
$$;
rollback;
