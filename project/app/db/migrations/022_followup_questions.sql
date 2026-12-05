-- Follow-up questions after a report. Applied manually in Supabase SQL Editor, after 021.
--
-- The tables were created in 004 (report_followups, report_additions with the
-- followup_answers/followup_skipped kinds) and add_report_addition (005) already stores
-- answers and closes the question set. This migration adds the missing pieces:
-- * questions_en: the English copy of the issued questions, with the detail each one
--   covers. The analysis reads answers through it; it is never sent to the reporter.
-- * issue_report_followups: the worker issues round 1 once, after the first completed
--   analysis that lists missing details.
-- * Answers re-queue the analysis once, through the 017 re-run trigger (shared cap of two
--   re-runs per report), like tap details. Skipping does not.
begin;

alter table public.report_followups
  add column questions_en jsonb not null default '[]'::jsonb
    check (jsonb_typeof(questions_en) = 'array' and pg_column_size(questions_en) <= 8192);

-- Withdrawal (005) empties the questions; empty the English copy with them.
create function public.report_followups_clear_cancelled() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if new.state = 'cancelled' then
    new.questions_en := '[]'::jsonb;
  end if;
  return new;
end;
$$;
create trigger report_followups_clear_cancelled before update on public.report_followups
  for each row execute function public.report_followups_clear_cancelled();

create function public.issue_report_followups(
  p_report_id uuid, p_country text, p_region text, p_questions jsonb, p_questions_en jsonb
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text; v_id uuid;
begin
  if jsonb_typeof(p_questions) is distinct from 'array' or jsonb_array_length(p_questions) not between 1 and 3
      or jsonb_typeof(p_questions_en) is distinct from 'array'
      or jsonb_array_length(p_questions_en) <> jsonb_array_length(p_questions) then
    raise exception 'question_set_invalid';
  end if;
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region for update;
  if not found or v_status <> 'received' then
    return jsonb_build_object('issued', false);
  end if;
  -- Round 1 only, once: a re-run of the analysis never issues a second set.
  insert into public.report_followups (report_id, country, region, round, state, questions, questions_en)
    values (p_report_id, p_country, p_region, 1, 'ready', p_questions, p_questions_en)
    on conflict (report_id, round) do nothing
    returning id into v_id;
  return jsonb_build_object('issued', v_id is not null, 'question_set_id', v_id);
end;
$$;
revoke all on function public.issue_report_followups(uuid, text, text, jsonb, jsonb)
  from public, anon, authenticated;
grant execute on function public.issue_report_followups(uuid, text, text, jsonb, jsonb) to service_role;
revoke all on function public.report_followups_clear_cancelled() from public, anon, authenticated;

-- Answers re-queue the analysis, as tap details do (017). Same cap: two re-runs per report.
-- Drop 017's check by its definition rather than an assumed generated name.
do $$
declare c record;
begin
  for c in select con.conname from pg_constraint con
            where con.conrelid = 'public.report_analyses'::regclass and con.contype = 'c'
              and pg_get_constraintdef(con.oid) like '%reanalysis_reason%'
  loop
    execute format('alter table public.report_analyses drop constraint %I', c.conname);
  end loop;
end $$;
alter table public.report_analyses add constraint report_analyses_reanalysis_reason_check
  check (reanalysis_reason in ('tap_details', 'followup_answers'));

create or replace function public.report_requeue_analysis_for_tap_details()
returns trigger language plpgsql security invoker set search_path = ''
as $$
begin
  if new.kind not in ('tap_details', 'followup_answers') then
    return new;
  end if;
  update public.report_analyses a
     set previous_state = case when a.state = 'pending' then a.previous_state else a.state end,
         state = 'pending',
         generation_token = gen_random_uuid(),
         analysis_round = a.analysis_round + 1,
         reanalysis_reason = new.kind,
         updated_at = now()
   where a.report_id = new.report_id and a.country = new.country and a.region = new.region
     and a.analysis_round < 3;
  return new;
end;
$$;

commit;
notify pgrst, 'reload schema';
