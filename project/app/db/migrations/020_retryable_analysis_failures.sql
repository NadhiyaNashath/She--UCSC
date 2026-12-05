-- Temporary model failures are retried. Applied manually in Supabase SQL Editor, after 019.
--
-- Until now a failed analysis was final, whatever the cause: a two-minute Groq
-- outage or rate limit left every report submitted in that window without AI
-- triage. Now:
-- * A failure still opens the failed-analysis officer case at once (016), so no
--   report waits for a retry, and an urgent one keeps its high priority.
-- * When the cause was temporary (rate limit or timeout), the worker also marks
--   the row retryable (mark_report_analysis_retryable).
-- * The stale sweep re-runs retryable failures at most twice per report
--   (retry_report_analysis): the row goes back to pending with a new
--   generation token, so a late result from the failed run cannot be saved.
-- * A retry that succeeds completes the analysis as usual; the officer case
--   already open stays open, now with the analysis, and an escalating result
--   can still raise it to high priority (017). A retry never closes a case.
begin;

alter table public.report_analyses
  add column attempts smallint not null default 0 check (attempts between 0 and 2),
  add column retryable boolean not null default false;

create index report_analyses_retryable_idx on public.report_analyses (updated_at)
  where state = 'failed' and retryable;

create function public.mark_report_analysis_retryable(
  p_report_id uuid, p_country text, p_region text, p_generation_token uuid
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
begin
  update public.report_analyses a set retryable = true, updated_at = now()
   where a.report_id = p_report_id and a.country = p_country and a.region = p_region
     and a.generation_token = p_generation_token and a.state = 'failed';
  return jsonb_build_object('marked', found);
end;
$$;

create function public.retry_report_analysis(p_report_id uuid, p_country text, p_region text)
returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v_status text;
begin
  -- Lock order matches completion and withdrawal: report first, then its analysis.
  select r.status into v_status from public.reports r
   where r.id = p_report_id and r.country = p_country and r.region = p_region for update;
  if not found or v_status <> 'received' then
    return jsonb_build_object('retried', false);
  end if;
  update public.report_analyses a
     set state = 'pending', retryable = false, attempts = a.attempts + 1,
         generation_token = gen_random_uuid(), completed_at = null, updated_at = now()
   where a.report_id = p_report_id and a.country = p_country and a.region = p_region
     and a.state = 'failed' and a.retryable and a.attempts < 2;
  return jsonb_build_object('retried', found);
end;
$$;

revoke all on function public.mark_report_analysis_retryable(uuid, text, text, uuid)
  from public, anon, authenticated;
grant execute on function public.mark_report_analysis_retryable(uuid, text, text, uuid) to service_role;
revoke all on function public.retry_report_analysis(uuid, text, text) from public, anon, authenticated;
grant execute on function public.retry_report_analysis(uuid, text, text) to service_role;

commit;
notify pgrst, 'reload schema';
