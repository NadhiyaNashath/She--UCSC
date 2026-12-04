-- Applied manually in Supabase SQL Editor, after 006, 012, 015 and 016.
--
-- Tap details (lighting, crowd, setting, transport) are added after a report is
-- submitted, usually after its analysis has finished. Adding them now re-queues
-- the analysis once so the incident analysis agent can read them.
--
-- Guarantees:
-- * The previous result stays in the row while the re-run is pending; it is
--   restored if the re-run fails (restore_report_analysis), never lost.
-- * A re-run can raise a still-open case from standard to high priority, never
--   lower it, and never closes or removes a case. The worker also keeps
--   severity and red flags from going down (job.py).
-- * At most two re-runs per report (analysis_round <= 3).
-- * An in-flight run is superseded by rotating the generation token, so a
--   result computed without the tap details cannot overwrite the re-run.

begin;

alter table public.report_analyses
  add column analysis_round smallint not null default 1 check (analysis_round between 1 and 3),
  add column reanalysis_reason text check (reanalysis_reason in ('tap_details')),
  add column previous_state text check (previous_state in ('completed','failed'));

create or replace function public.report_requeue_analysis_for_tap_details()
returns trigger language plpgsql security invoker set search_path = ''
as $$
begin
  if new.kind <> 'tap_details' then
    return new;
  end if;
  update public.report_analyses a
     set previous_state = case when a.state = 'pending' then a.previous_state else a.state end,
         state = 'pending',
         generation_token = gen_random_uuid(),
         analysis_round = a.analysis_round + 1,
         reanalysis_reason = 'tap_details',
         updated_at = now()
   where a.report_id = new.report_id and a.country = new.country and a.region = new.region
     and a.analysis_round < 3;
  return new;
end;
$$;

drop trigger if exists report_additions_requeue_analysis on public.report_additions;
create trigger report_additions_requeue_analysis after insert on public.report_additions
  for each row execute function public.report_requeue_analysis_for_tap_details();

-- A failed re-run puts the previous completed result back instead of discarding it.
create or replace function public.restore_report_analysis(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_row public.report_analyses%rowtype;
begin
  select * into v_row from public.report_analyses a
   where a.report_id = p_report_id and a.country = p_country and a.region = p_region
     and a.generation_token = p_generation_token and a.state = 'pending' for update;
  if not found then raise exception 'analysis_superseded'; end if;
  if v_row.previous_state is distinct from 'completed' or v_row.severity is null then
    return jsonb_build_object('restored', false);
  end if;
  update public.report_analyses a
     set state = 'completed', generation_token = gen_random_uuid(), updated_at = now()
   where a.report_id = p_report_id;
  return jsonb_build_object('restored', true);
end;
$$;

-- Same as 006, except that an escalating completion upgrades an open
-- standard-priority case to high (for example a re-run with tap details
-- confirming a red flag). It never lowers priority or reopens a closed case.
create or replace function public.complete_report_analysis(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid,
  p_incident_type text, p_severity text, p_confidence numeric, p_red_flags text[],
  p_missing_details text[], p_summary_en text, p_prompt_version text, p_model_id text,
  p_escalate boolean, p_priority text, p_reason text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text; v_row public.report_analyses%rowtype;
begin
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region for update;
  if not found then raise exception 'report_not_found'; end if;
  if v_status <> 'received' then raise exception 'report_withdrawn'; end if;

  select * into v_row from public.report_analyses a
   where a.report_id = p_report_id and a.generation_token = p_generation_token and a.state = 'pending' for update;
  if not found then raise exception 'analysis_superseded'; end if;

  update public.report_analyses a set state = 'completed', incident_type = p_incident_type,
         severity = p_severity, confidence = p_confidence, red_flags = p_red_flags,
         missing_details = p_missing_details, summary_en = p_summary_en,
         prompt_version = p_prompt_version, model_id = p_model_id, needs_human_review = p_escalate,
         completed_at = now(), updated_at = now()
   where a.report_id = p_report_id;

  if p_escalate then
    insert into public.report_cases (report_id, country, region, priority, reason)
      values (p_report_id, p_country, p_region, p_priority, p_reason)
      on conflict on constraint report_cases_report_id_key do update
        set priority = 'high', updated_at = now()
        where public.report_cases.priority = 'standard' and excluded.priority = 'high'
          and public.report_cases.state in ('open','in_review','info_requested');
  end if;
  return jsonb_build_object('escalated', p_escalate);
end;
$$;

do $$
declare f record;
begin
  for f in select p.oid::regprocedure as sig from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public' and p.proname in (
     'restore_report_analysis', 'complete_report_analysis', 'report_requeue_analysis_for_tap_details')
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    execute format('grant execute on function %s to service_role', f.sig);
  end loop;
end $$;

commit;
notify pgrst, 'reload schema';
