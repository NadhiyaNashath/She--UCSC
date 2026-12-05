-- Development SQL smoke test AFTER migration 022 (and 017, 019). All changes roll back.
begin;
do $$
declare
  a uuid := gen_random_uuid();
  owner text := encode(sha256(gen_random_uuid()::text::bytea), 'hex');
  q uuid := gen_random_uuid();
  v_questions jsonb;
  v_questions_en jsonb;
  issued jsonb;
  added jsonb;
  set_id uuid;
begin
  if has_function_privilege('authenticated', 'public.issue_report_followups(uuid,text,text,jsonb,jsonb)', 'EXECUTE')
      or has_function_privilege('anon', 'public.issue_report_followups(uuid,text,text,jsonb,jsonb)', 'EXECUTE') then
    raise exception 'issue_function_not_private';
  end if;
  insert into public.reports (id, reference_code, country, region, source_revision, input_method,
    subject, redacted_source_text, english_text, language, language_source, translation_status)
  values (a, 'FQ-' || upper(substr(replace(a::text, '-', ''), 1, 16)), 'lk', 'western', 1, 'text',
    'me', 'Fictional test report.', 'Fictional test report.', 'en', 'detected', 'not_required');
  insert into public.report_owners (report_id, owner_hash, country, region) values (a, owner, 'lk', 'western');
  -- The first analysis completed (rows from 019 start pending).
  update public.report_analyses set state = 'completed', incident_type = 'other', severity = 'low',
    confidence = 0.9, summary_en = 'A fictional incident.', missing_details = '{time}', completed_at = now()
   where report_id = a;

  v_questions := jsonb_build_array(jsonb_build_object('question_id', q, 'prompt', 'Roughly when did it happen?',
    'language', 'en', 'answer_type', 'single_choice', 'skippable', true,
    'options', jsonb_build_array(jsonb_build_object('option_id', 'o1', 'label', 'Morning'),
                                 jsonb_build_object('option_id', 'not_sure', 'label', 'Not sure'))));
  v_questions_en := jsonb_build_array(jsonb_build_object('question_id', q, 'field', 'time',
    'prompt', 'Roughly when did it happen?',
    'options', jsonb_build_array(jsonb_build_object('option_id', 'o1', 'label', 'Morning'),
                                 jsonb_build_object('option_id', 'not_sure', 'label', 'Not sure'))));

  -- Round 1 is issued once.
  issued := public.issue_report_followups(a, 'lk', 'western', v_questions, v_questions_en);
  if not (issued->>'issued')::boolean then raise exception 'not_issued'; end if;
  set_id := (issued->>'question_set_id')::uuid;
  if (public.issue_report_followups(a, 'lk', 'western', v_questions, v_questions_en)->>'issued')::boolean then
    raise exception 'issued_twice';
  end if;
  begin
    perform public.issue_report_followups(a, 'lk', 'western', '[]'::jsonb, '[]'::jsonb);
    raise exception 'empty_set_accepted';
  exception when others then
    if sqlerrm <> 'question_set_invalid' then raise; end if;
  end;

  -- Answering closes the set and re-queues the analysis once, as tap details do.
  added := public.add_report_addition(owner, 'lk', 'western', a, gen_random_uuid(), repeat('0', 64),
    'followup_answers', set_id, jsonb_build_object('round', 1,
      'answers', jsonb_build_array(jsonb_build_object('question_id', q, 'option_id', 'o1'))));
  if not (added->>'created')::boolean then raise exception 'answers_not_stored'; end if;
  if not exists (select 1 from public.report_followups where id = set_id and state = 'answered') then
    raise exception 'set_not_closed';
  end if;
  if not exists (select 1 from public.report_analyses where report_id = a and state = 'pending'
      and reanalysis_reason = 'followup_answers' and analysis_round = 2 and previous_state = 'completed') then
    raise exception 'answers_did_not_requeue';
  end if;

  -- Withdrawal empties both copies of the questions.
  update public.report_followups set state = 'ready', closed_at = null where id = set_id;
  update public.reports set status = 'withdrawn', withdrawn_at = now() where id = a;
  update public.report_followups set state = 'cancelled', questions = '[]'::jsonb, closed_at = now()
   where id = set_id;
  if exists (select 1 from public.report_followups where id = set_id and questions_en <> '[]'::jsonb) then
    raise exception 'english_copy_kept';
  end if;
  if (public.issue_report_followups(a, 'lk', 'western', v_questions, v_questions_en)->>'issued')::boolean then
    raise exception 'withdrawn_report_issued';
  end if;
end;
$$;
rollback;
