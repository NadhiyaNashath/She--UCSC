begin;

alter table public.report_analyses
  add column severity_review_trace jsonb not null default '[]'::jsonb
  constraint report_analyses_severity_review_trace_array
  check (jsonb_typeof(severity_review_trace) = 'array');

create or replace function public.complete_report_analysis_with_trace(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid,
  p_incident_type text, p_severity text, p_confidence numeric, p_red_flags text[],
  p_missing_details text[], p_summary_en text, p_prompt_version text, p_model_id text,
  p_escalate boolean, p_priority text, p_reason text, p_severity_review_trace jsonb
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_result jsonb;
begin
  if p_severity_review_trace is null
     or jsonb_typeof(p_severity_review_trace) <> 'array' then
    raise exception 'severity_review_trace_invalid';
  end if;
  if jsonb_array_length(p_severity_review_trace) > 1 then
    raise exception 'severity_review_trace_invalid';
  end if;
  if exists (
    select 1
      from jsonb_array_elements(p_severity_review_trace) as entries(entry)
     where case
       when jsonb_typeof(entry) = 'object' then
         jsonb_object_length(entry) <> 2
         or (
           entry ->> 'stage' is distinct from 'critic'
            and entry ->> 'stage' is distinct from 'reviser'
            and entry ->> 'stage' is distinct from 'critic_after_revision'
         )
         or entry ->> 'reason_code' is distinct from 'critic_unavailable'
       else true
     end
  ) then
    raise exception 'severity_review_trace_invalid';
  end if;

  v_result := public.complete_report_analysis(
    p_report_id, p_country, p_region, p_generation_token,
    p_incident_type, p_severity, p_confidence, p_red_flags,
    p_missing_details, p_summary_en, p_prompt_version, p_model_id,
    p_escalate, p_priority, p_reason
  );
  update public.report_analyses
     set severity_review_trace = p_severity_review_trace
   where report_id = p_report_id
     and generation_token = p_generation_token
     and state = 'completed';
  if not found then
    raise exception 'analysis_superseded';
  end if;
  return v_result;
end;
$$;

revoke all on function public.complete_report_analysis_with_trace(
  uuid, text, text, uuid, text, text, numeric, text[], text[], text,
  text, text, boolean, text, text, jsonb
) from public, anon, authenticated;
grant execute on function public.complete_report_analysis_with_trace(
  uuid, text, text, uuid, text, text, numeric, text[], text[], text,
  text, text, boolean, text, text, jsonb
) to service_role;

commit;
notify pgrst, 'reload schema';
