-- Applied manually in Supabase SQL Editor, after 006_incident_analysis.sql.
--
-- A failed analysis still opens an officer case with reason 'analysis_failed'.
-- This variant lets the worker set that case's priority. The worker passes
-- 'high' when the classifier had already found a serious red flag or rated
-- the report high before a later stage failed, so a stage failure can never
-- demote an urgent report to the standard queue.
--
-- The original fail_report_analysis is unchanged. The backend falls back to it
-- if this function is missing, so a case is always opened.

begin;

create or replace function public.fail_report_analysis_with_priority(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid,
  p_priority text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text;
begin
  if p_priority is null or p_priority not in ('high','standard') then
    raise exception 'priority_invalid';
  end if;
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region for update;
  if not found then raise exception 'report_not_found'; end if;
  if v_status <> 'received' then raise exception 'report_withdrawn'; end if;
  update public.report_analyses a set state = 'failed', needs_human_review = true,
         completed_at = now(), updated_at = now()
   where a.report_id = p_report_id and a.generation_token = p_generation_token and a.state = 'pending';
  if not found then raise exception 'analysis_superseded'; end if;
  insert into public.report_cases (report_id, country, region, priority, reason)
    values (p_report_id, p_country, p_region, p_priority, 'analysis_failed')
    on conflict on constraint report_cases_report_id_key do nothing;
  return jsonb_build_object('escalated', true);
end;
$$;

revoke all on function public.fail_report_analysis_with_priority(
  uuid, text, text, uuid, text
) from public, anon, authenticated;
grant execute on function public.fail_report_analysis_with_priority(
  uuid, text, text, uuid, text
) to service_role;

commit;
notify pgrst, 'reload schema';
