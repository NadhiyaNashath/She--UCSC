-- Durable start of the incident analysis. Applied manually in Supabase SQL Editor, after 018.
--
-- Until now the pending report_analyses row was created only when the background
-- job ran (start_report_analysis). If the process stopped between the 201
-- response and the job, the report had no analysis row, so the stale-analysis
-- sweep could never find it: no analysis and no officer case, permanently.
--
-- Now the pending row is created in the same transaction as its report, like the
-- integrity queue (008). The API still starts the job straight away; if that job
-- is lost, the 15-minute sweep finds the row once it is 5 minutes old.
-- start_report_analysis is unchanged: it already does "insert ... on conflict do
-- nothing" and returns the existing row.
begin;

create function public.queue_report_analysis() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if new.status = 'received' then
    insert into public.report_analyses (report_id, country, region)
      values (new.id, new.country, new.region)
      on conflict on constraint report_analyses_pkey do nothing;
  end if;
  return new;
end;
$$;
create trigger reports_queue_analysis after insert on public.reports
  for each row execute function public.queue_report_analysis();
revoke all on function public.queue_report_analysis() from public, anon, authenticated;

-- Reports from the last 7 days whose analysis never started: give the sweep a row
-- to find. Older ones are left alone, so applying this to a development database
-- does not start a burst of model calls on old test reports.
insert into public.report_analyses (report_id, country, region)
select r.id, r.country, r.region
  from public.reports r
 where r.status = 'received'
   and r.received_at > now() - interval '7 days'
   and not exists (select 1 from public.report_analyses a where a.report_id = r.id)
on conflict on constraint report_analyses_pkey do nothing;

commit;
