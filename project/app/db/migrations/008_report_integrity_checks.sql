-- Apply after 004/005. Adds metadata-only Integrity work/results for NEW reports.
-- Does not backfill, rewrite or delete existing reports. Backend service role only.
begin;

create table public.report_integrity_checks (
  report_id uuid primary key,
  country text not null,
  region text not null,
  state text not null default 'pending'
    check (state in ('pending','processing','completed','partial','blocked','failed','cancelled')),
  attempts integer not null default 0 check (attempts between 0 and 3),
  available_at timestamptz not null default now(),
  lease_token uuid,
  lease_expires_at timestamptz,
  flags text[] not null default '{}',
  result jsonb,
  updated_at timestamptz not null default now(),
  foreign key (report_id, country, region) references public.reports (id, country, region) on delete cascade,
  check ((state = 'processing' and lease_token is not null and lease_expires_at is not null)
      or (state <> 'processing' and lease_token is null and lease_expires_at is null)),
  check (result is null or (jsonb_typeof(result) = 'object' and octet_length(result::text) <= 200000)),
  check (flags <@ array['possible_duplicate','possible_spam','repeated_characters','repeated_words',
                       'repeated_passages','excessive_links','similar_report_burst']::text[])
);
create index report_integrity_work_idx on public.report_integrity_checks (state, available_at, report_id);
alter table public.report_integrity_checks enable row level security;
revoke all on public.report_integrity_checks from public, anon, authenticated;
grant select, insert, update, delete on public.report_integrity_checks to service_role;

-- A job is created in the same transaction as its report. Restarting the API
-- cannot lose it. Idempotent report replays do not insert another report/job.
create function public.queue_report_integrity_check() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  if tg_op = 'INSERT' and new.status = 'received' then
    insert into public.report_integrity_checks (report_id, country, region)
      values (new.id, new.country, new.region) on conflict (report_id) do nothing;
  elsif tg_op = 'UPDATE' and new.status = 'withdrawn' then
    update public.report_integrity_checks set state = 'cancelled', flags = '{}', result = null,
      lease_token = null, lease_expires_at = null, updated_at = now()
      where report_id = new.id;
  end if;
  return new;
end;
$$;
create trigger reports_queue_integrity after insert or update of status on public.reports
  for each row execute function public.queue_report_integrity_check();

create function public.claim_report_integrity_check() returns jsonb
language plpgsql security invoker set search_path = '' as $$
declare v_job public.report_integrity_checks%rowtype;
begin
  -- A worker crash on its last attempt must also reach a terminal state.
  update public.report_integrity_checks set state = 'failed', lease_token = null,
    lease_expires_at = null, updated_at = now()
    where state = 'processing' and lease_expires_at <= now() and attempts >= 3;
  select c.* into v_job from public.report_integrity_checks c
    join public.reports r on (r.id, r.country, r.region) = (c.report_id, c.country, c.region)
    where r.status = 'received' and c.attempts < 3
      and ((c.state = 'pending' and c.available_at <= now())
        or (c.state = 'processing' and c.lease_expires_at <= now()))
    order by c.available_at, c.report_id limit 1 for update of c skip locked;
  if not found then return null; end if;
  update public.report_integrity_checks set state = 'processing', attempts = attempts + 1,
    lease_token = gen_random_uuid(), lease_expires_at = now() + interval '60 seconds', updated_at = now()
    where report_id = v_job.report_id returning * into v_job;
  return jsonb_build_object('report_id', v_job.report_id, 'country', v_job.country, 'region', v_job.region,
                           'lease_token', v_job.lease_token, 'attempt', v_job.attempts);
end;
$$;

create function public.finish_report_integrity_check(p_report_id uuid, p_lease_token uuid, p_result jsonb)
returns boolean language plpgsql security invoker set search_path = '' as $$
declare
  v_status text;
  v_job public.report_integrity_checks%rowtype;
  v_flags text[];
begin
  if p_result is null or jsonb_typeof(p_result) <> 'object' or octet_length(p_result::text) > 200000
      or coalesce(p_result->>'status', '') not in ('completed','partial','blocked','unavailable')
      or jsonb_typeof(p_result->'flags') is distinct from 'array'
      or not (p_result ?& array['status','reason','flags','privacy','duplicates','spam'])
      or (p_result - array['status','reason','flags','privacy','duplicates','spam']) <> '{}'::jsonb then
    raise exception 'invalid_integrity_result';
  end if;
  v_flags := array(select jsonb_array_elements_text(p_result->'flags'));
  -- Lock order matches withdrawal: report first, then its work/result row.
  select r.status into v_status from public.reports r where r.id = p_report_id for update;
  if not found then return false; end if;
  select * into v_job from public.report_integrity_checks where report_id = p_report_id for update;
  if not found or v_job.state <> 'processing' or v_job.lease_token <> p_lease_token
      or p_lease_token is null or v_job.lease_expires_at <= now() then return false; end if;
  if v_status <> 'received' then
    update public.report_integrity_checks set state = 'cancelled', flags = '{}', result = null,
      lease_token = null, lease_expires_at = null, updated_at = now() where report_id = p_report_id;
    return false;
  end if;
  update public.report_integrity_checks set
    state = case when p_result->>'status' = 'unavailable'
      then case when attempts < 3 then 'pending' else 'failed' end else p_result->>'status' end,
    available_at = now() + attempts * interval '15 seconds',
    result = p_result, flags = v_flags, lease_token = null, lease_expires_at = null, updated_at = now()
    where report_id = p_report_id;
  return true;
end;
$$;

revoke all on function public.queue_report_integrity_check() from public, anon, authenticated;
revoke all on function public.claim_report_integrity_check() from public, anon, authenticated;
revoke all on function public.finish_report_integrity_check(uuid, uuid, jsonb) from public, anon, authenticated;
grant execute on function public.queue_report_integrity_check() to service_role;
grant execute on function public.claim_report_integrity_check() to service_role;
grant execute on function public.finish_report_integrity_check(uuid, uuid, jsonb) to service_role;
commit;
notify pgrst, 'reload schema';
