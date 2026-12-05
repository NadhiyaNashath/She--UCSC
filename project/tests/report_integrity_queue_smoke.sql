-- Development SQL smoke test AFTER migration 008. All changes roll back.
-- Pause the app worker during this test to make the fixture's lease assertions deterministic.
-- Since 018 Integrity waits while a report's analysis is pending and recent, and since 019
-- every report gets a pending analysis row on insert: the fixtures backdate it (no-op before 019).
begin;
do $$
declare
  a uuid := gen_random_uuid();
  b uuid := gen_random_uuid();
  first_job jsonb;
  second_job jsonb;
  third_job jsonb;
  failed_result jsonb := '{"status":"unavailable","reason":"PATTERN_CHECK_UNAVAILABLE", "flags":[], "privacy":{},"duplicates":{},"spam":{}}';
  checked_result jsonb := '{"status":"completed","reason":"CHECKED","flags":[],"privacy":{},"duplicates":{},"spam":{}}';
begin
  if has_table_privilege('anon', 'public.report_integrity_checks', 'SELECT')
      or has_table_privilege('authenticated', 'public.report_integrity_checks', 'SELECT')
      or has_function_privilege('authenticated', 'public.claim_report_integrity_check()', 'EXECUTE') then
    raise exception 'integrity_access_not_private';
  end if;
  insert into public.reports (id, reference_code, country, region, source_revision, input_method,
    subject, redacted_source_text, english_text, language, language_source, translation_status)
  values (a, 'IT-' || upper(substr(replace(a::text, '-', ''), 1, 16)), 'lk', 'western', 1, 'text',
    'me', 'Fictional test report.', 'Fictional test report.', 'en', 'detected', 'not_required');
  if not exists (select 1 from public.report_integrity_checks where report_id = a and state = 'pending') then
    raise exception 'report_did_not_queue';
  end if;
  update public.report_analyses set updated_at = now() - interval '6 minutes' where report_id = a;
  update public.report_integrity_checks set available_at = '-infinity' where report_id = a;
  first_job := public.claim_report_integrity_check();
  if first_job is null or first_job->>'report_id' <> a::text or first_job->>'attempt' <> '1' then
    raise exception 'job_not_claimed';
  end if;
  if not public.finish_report_integrity_check(a, (first_job->>'lease_token')::uuid, checked_result) then
    raise exception 'completion_failed';
  end if;
  if public.finish_report_integrity_check(a, (first_job->>'lease_token')::uuid, checked_result) then
    raise exception 'completion_replayed';
  end if;
  update public.reports set status = 'withdrawn', withdrawn_at = now() where id = a;
  if not exists (select 1 from public.report_integrity_checks
      where report_id = a and state = 'cancelled' and result is null and flags = '{}') then
    raise exception 'withdrawal_not_cancelled';
  end if;
  delete from public.reports where id = a;
  if exists (select 1 from public.report_integrity_checks where report_id = a) then raise exception 'delete_not_cascaded'; end if;

  insert into public.reports (id, reference_code, country, region, source_revision, input_method,
    subject, redacted_source_text, english_text, language, language_source, translation_status)
  values (b, 'IT-' || upper(substr(replace(b::text, '-', ''), 1, 16)), 'lk', 'western', 1, 'text',
    'me', 'Fictional retry report.', 'Fictional retry report.', 'en', 'detected', 'not_required');
  update public.report_analyses set updated_at = now() - interval '6 minutes' where report_id = b;
  update public.report_integrity_checks set available_at = '-infinity' where report_id = b;
  first_job := public.claim_report_integrity_check();
  if first_job is null or first_job->>'report_id' <> b::text then raise exception 'retry_job_not_claimed'; end if;
  update public.report_integrity_checks set lease_expires_at = now() - interval '1 second' where report_id = b;
  second_job := public.claim_report_integrity_check();
  if second_job is null or second_job->>'report_id' <> b::text or second_job->>'attempt' <> '2' then
    raise exception 'lease_not_recovered';
  end if;
  if public.finish_report_integrity_check(b, (first_job->>'lease_token')::uuid, checked_result) then
    raise exception 'stale_worker_accepted';
  end if;
  perform public.finish_report_integrity_check(b, (second_job->>'lease_token')::uuid, failed_result);
  update public.report_integrity_checks set available_at = '-infinity' where report_id = b;
  third_job := public.claim_report_integrity_check();
  if third_job is null or third_job->>'attempt' <> '3' then raise exception 'third_attempt_not_claimed'; end if;
  perform public.finish_report_integrity_check(b, (third_job->>'lease_token')::uuid, failed_result);
  if not exists (select 1 from public.report_integrity_checks where report_id = b and state = 'failed' and attempts = 3) then
    raise exception 'retry_limit_not_enforced';
  end if;
end;
$$;
rollback;
