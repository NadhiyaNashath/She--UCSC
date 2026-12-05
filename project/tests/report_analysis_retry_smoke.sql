-- Development SQL smoke test AFTER migration 020 (and 016, 017, 019). All changes roll back.
begin;
do $$
declare
  a uuid := gen_random_uuid();
  b uuid := gen_random_uuid();
  c uuid := gen_random_uuid();
  token uuid;
  old_token uuid;
  round int;
begin
  if has_function_privilege('authenticated', 'public.retry_report_analysis(uuid,text,text)', 'EXECUTE')
      or has_function_privilege('anon', 'public.retry_report_analysis(uuid,text,text)', 'EXECUTE')
      or has_function_privilege('authenticated', 'public.mark_report_analysis_retryable(uuid,text,text,uuid)', 'EXECUTE')
      or has_function_privilege('anon', 'public.mark_report_analysis_retryable(uuid,text,text,uuid)', 'EXECUTE') then
    raise exception 'retry_functions_not_private';
  end if;
  insert into public.reports (id, reference_code, country, region, source_revision, input_method,
    subject, redacted_source_text, english_text, language, language_source, translation_status)
  select id, 'RT-' || upper(substr(replace(id::text, '-', ''), 1, 16)), 'lk', 'western', 1, 'text',
    'me', 'Fictional test report.', 'Fictional test report.', 'en', 'detected', 'not_required'
  from unnest(array[a, b, c]) as fixture(id);

  -- Report a: at most two retries.
  for round in 1..3 loop
    select generation_token into token from public.report_analyses where report_id = a and state = 'pending';
    perform public.fail_report_analysis_with_priority(a, 'lk', 'western', token, 'standard');
    if (public.mark_report_analysis_retryable(a, 'lk', 'western', gen_random_uuid())->>'marked')::boolean then
      raise exception 'mark_accepted_wrong_token';
    end if;
    if not (public.mark_report_analysis_retryable(a, 'lk', 'western', token)->>'marked')::boolean then
      raise exception 'mark_failed';
    end if;
    if round < 3 then
      if not (public.retry_report_analysis(a, 'lk', 'western')->>'retried')::boolean then
        raise exception 'retry_not_allowed_round_%', round;
      end if;
      if not exists (select 1 from public.report_analyses where report_id = a and state = 'pending'
          and attempts = round and not retryable and generation_token <> token) then
        raise exception 'retry_state_wrong_round_%', round;
      end if;
    elsif (public.retry_report_analysis(a, 'lk', 'western')->>'retried')::boolean then
      raise exception 'third_retry_allowed';
    end if;
  end loop;
  if (select count(*) from public.report_cases where report_id = a) <> 1 then
    raise exception 'retries_changed_the_case';
  end if;

  -- Report b: a retry that succeeds completes the analysis; the officer case stays.
  select generation_token into old_token from public.report_analyses where report_id = b;
  perform public.fail_report_analysis_with_priority(b, 'lk', 'western', old_token, 'high');
  perform public.mark_report_analysis_retryable(b, 'lk', 'western', old_token);
  perform public.retry_report_analysis(b, 'lk', 'western');
  select generation_token into token from public.report_analyses where report_id = b;
  begin
    perform public.complete_report_analysis(b, 'lk', 'western', old_token, 'other', 'low', 0.9,
      '{}', '{}', 'A fictional incident.', 'smoke', 'smoke', false, null, null);
    raise exception 'old_token_completed';
  exception when others then
    if sqlerrm <> 'analysis_superseded' then raise; end if;
  end;
  perform public.complete_report_analysis(b, 'lk', 'western', token, 'other', 'low', 0.9,
    '{}', '{}', 'A fictional incident.', 'smoke', 'smoke', false, null, null);
  if not exists (select 1 from public.report_analyses where report_id = b and state = 'completed') then
    raise exception 'retry_not_completed';
  end if;
  if not exists (select 1 from public.report_cases where report_id = b and priority = 'high'
      and reason = 'analysis_failed' and state = 'open') then
    raise exception 'case_lost_after_retry';
  end if;

  -- Report c: a withdrawn report is never retried.
  select generation_token into token from public.report_analyses where report_id = c;
  perform public.fail_report_analysis_with_priority(c, 'lk', 'western', token, 'standard');
  perform public.mark_report_analysis_retryable(c, 'lk', 'western', token);
  update public.reports set status = 'withdrawn', withdrawn_at = now() where id = c;
  if (public.retry_report_analysis(c, 'lk', 'western')->>'retried')::boolean then
    raise exception 'withdrawn_report_retried';
  end if;
end;
$$;
rollback;
