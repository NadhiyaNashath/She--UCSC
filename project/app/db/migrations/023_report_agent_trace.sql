-- Apply after 022. Stores each report's agent handoffs (claim c3) next to the analysis
-- that produced them. Only fixed codes, numbers and booleans: every string must be one
-- word of letters, digits and underscores, so no report text, summary or identity fits.
-- The trace belongs to one analysis generation: a re-run or a withdrawal clears it, and
-- deleting the report deletes it with the report_analyses row (006 cascade).
begin;

alter table public.report_analyses
  add column agent_trace jsonb
  constraint report_analyses_agent_trace_object check (
    agent_trace is null or (jsonb_typeof(agent_trace) = 'object'
      and octet_length(agent_trace::text) <= 8000));

create function public.record_report_agent_trace(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid, p_trace jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare v_status text;
begin
  if p_trace is null or jsonb_typeof(p_trace) <> 'object'
    or octet_length(p_trace::text) > 8000
    or not (p_trace ?& array['steps','revisions','urgent_revision_skipped','decision','escalate',
      'integrity_recorded'])
    or (p_trace - array['steps','revisions','reanalysis_reason','urgent_revision_skipped',
      'evidence_quality','decision','escalate','priority','case_reason','integrity_recorded']) <> '{}'::jsonb
    or jsonb_typeof(p_trace->'steps') is distinct from 'array'
    or jsonb_array_length(p_trace->'steps') not between 1 and 6
    or jsonb_typeof(p_trace->'revisions') is distinct from 'number'
    or (p_trace->>'revisions')::numeric not in (0, 1)
    or coalesce(p_trace->>'decision','') not in ('hold','ask_follow_up','escalate','accept')
  then
    raise exception 'agent_trace_invalid';
  end if;
  -- Each step is an object naming its agent and kind, with only that agent's fields.
  if exists (
    select 1 from jsonb_array_elements(p_trace->'steps') s(step)
    where jsonb_typeof(step) <> 'object'
      or not (
        (step->>'agent' = 'incident_analysis' and step->>'kind' in ('analyse','revise')
          and (step - array['step','agent','kind','severity','incident_type','needs_follow_up',
            'missing','latency_ms']) = '{}'::jsonb)
        or (step->>'agent' = 'integrity' and step->>'kind' in ('check','recheck')
          and (step - array['step','agent','kind','passed','evidence_quality','request_reanalysis',
            'reasons','latency_ms']) = '{}'::jsonb))
  ) then raise exception 'agent_trace_invalid'; end if;
  -- The privacy rule: no string anywhere may hold more than one short code.
  if exists (
    select 1 from jsonb_path_query(p_trace, 'strict $.**') v(value)
    where jsonb_typeof(value) = 'string' and (value #>> '{}') !~ '^[A-Za-z0-9_]{1,64}$'
  ) then raise exception 'agent_trace_invalid'; end if;

  -- Same lock order as withdrawal and completion: report first, then its analysis.
  select status into v_status from public.reports
    where id = p_report_id and country = p_country and region = p_region for update;
  if not found or v_status <> 'received' then return jsonb_build_object('recorded', false); end if;
  update public.report_analyses set agent_trace = p_trace
    where report_id = p_report_id and country = p_country and region = p_region
      and generation_token = p_generation_token and state = 'completed';
  return jsonb_build_object('recorded', found);
end;
$$;

-- A re-run (tap details, follow-up answers, retry) starts a new generation: drop the old trace.
create function public.clear_report_agent_trace_on_new_generation() returns trigger
language plpgsql security invoker set search_path = '' as $$
begin
  if new.generation_token is distinct from old.generation_token then
    new.agent_trace := null;
  end if;
  return new;
end;
$$;
create trigger report_analysis_clear_agent_trace
  before update of generation_token on public.report_analyses
  for each row execute function public.clear_report_agent_trace_on_new_generation();

-- Withdrawal discards the trace, as 018 discards Integrity's graph result.
create function public.clear_report_agent_trace_on_withdrawal() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.status = 'withdrawn' and old.status is distinct from 'withdrawn' then
    update public.report_analyses set agent_trace = null
      where report_id = new.id and country = new.country and region = new.region
        and agent_trace is not null;
  end if;
  return new;
end;
$$;
create trigger report_withdrawal_clear_agent_trace
  after update of status on public.reports
  for each row execute function public.clear_report_agent_trace_on_withdrawal();

revoke all on function public.record_report_agent_trace(uuid, text, text, uuid, jsonb)
  from public, anon, authenticated;
grant execute on function public.record_report_agent_trace(uuid, text, text, uuid, jsonb) to service_role;
revoke all on function public.clear_report_agent_trace_on_new_generation() from public, anon, authenticated;
revoke all on function public.clear_report_agent_trace_on_withdrawal() from public, anon, authenticated;

commit;
notify pgrst, 'reload schema';
