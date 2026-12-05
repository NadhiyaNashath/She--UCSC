-- Development SQL smoke test AFTER migration 019. All changes roll back.
begin;
do $$
declare
  a uuid := gen_random_uuid();
  claim jsonb;
  token uuid;
begin
  if has_function_privilege('authenticated', 'public.queue_report_analysis()', 'EXECUTE')
      or has_function_privilege('anon', 'public.queue_report_analysis()', 'EXECUTE') then
    raise exception 'queue_function_not_private';
  end if;
  insert into public.reports (id, reference_code, country, region, source_revision, input_method,
    subject, redacted_source_text, english_text, language, language_source, translation_status)
  values (a, 'AQ-' || upper(substr(replace(a::text, '-', ''), 1, 16)), 'lk', 'western', 1, 'text',
    'me', 'Fictional test report.', 'Fictional test report.', 'en', 'detected', 'not_required');

  -- The report and its pending analysis are created together.
  select generation_token into token from public.report_analyses where report_id = a and state = 'pending';
  if token is null then raise exception 'report_did_not_queue_analysis'; end if;

  -- The job's start is unchanged and returns the queued row, not a new one.
  claim := public.start_report_analysis(a, 'lk', 'western');
  if claim->>'state' <> 'pending' or (claim->>'generation_token')::uuid <> token then
    raise exception 'start_did_not_reuse_queued_row';
  end if;
  if (select count(*) from public.report_analyses where report_id = a) <> 1 then
    raise exception 'duplicate_analysis_row';
  end if;

  -- A lost job leaves a row the stale sweep can find once it is old enough.
  update public.report_analyses set created_at = now() - interval '10 minutes' where report_id = a;
  if not exists (select 1 from public.report_analyses
      where report_id = a and state = 'pending' and created_at <= now() - interval '5 minutes') then
    raise exception 'sweep_cannot_find_lost_job';
  end if;

  delete from public.reports where id = a;
  if exists (select 1 from public.report_analyses where report_id = a) then
    raise exception 'analysis_row_not_cascaded';
  end if;
end;
$$;
rollback;
