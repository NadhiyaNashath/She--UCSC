-- Per-user limits on report preparation and creation. Applied manually in Supabase SQL Editor, after 020.
--
-- One account could otherwise use up the shared Groq budget (each preparation makes
-- several model calls) or flood the officer queue. Same pattern as the signup limit
-- (001, consume_signup_attempt): one row per owner and action, a rolling window kept
-- as an array of timestamps, and a row lock so API processes cannot race past it.
--
-- * The key is the report owner hash (keyed HMAC of the user id), never the user id.
-- * A retried create that already succeeded (its Idempotency-Key is recorded for this
--   owner) is not a new report and is not counted.
-- * The array keeps only the last day, so a row never holds more than the daily limit.
-- * The limits are passed by the API (REPORT_*_LIMIT_PER_HOUR / _PER_DAY settings).
begin;

create table public.report_rate_limits (
  owner_hash text not null check (owner_hash ~ '^[0-9a-f]{64}$'),
  action text not null check (action in ('prepare','create')),
  attempts timestamptz[] not null default '{}',
  constraint report_rate_limits_pkey primary key (owner_hash, action)
);
alter table public.report_rate_limits enable row level security;
revoke all on public.report_rate_limits from public, anon, authenticated;
grant select, insert, update, delete on public.report_rate_limits to service_role;

create function public.consume_report_attempt(
  p_owner_hash text, p_action text, p_max_per_hour integer, p_max_per_day integer,
  p_idempotency_key uuid default null
) returns boolean language plpgsql security invoker set search_path = ''
as $$
declare
  recent timestamptz[];
  instant timestamptz := clock_timestamp();
begin
  if p_max_per_hour < 1 or p_max_per_day < 1 or p_action not in ('prepare','create')
      or p_owner_hash !~ '^[0-9a-f]{64}$' then
    return false;
  end if;
  if p_idempotency_key is not null and exists (
      select 1 from public.report_idempotency_keys k
       where k.owner_hash = p_owner_hash and k.operation_kind = p_action
         and k.idempotency_key = p_idempotency_key) then
    return true;
  end if;
  -- Serialize contenders across API processes before reading/updating this row.
  insert into public.report_rate_limits (owner_hash, action) values (p_owner_hash, p_action)
    on conflict on constraint report_rate_limits_pkey do nothing;
  select array(select t from unnest(l.attempts) t where t > instant - interval '1 day')
    into recent from public.report_rate_limits l
   where l.owner_hash = p_owner_hash and l.action = p_action for update;
  if cardinality(recent) >= p_max_per_day
      or (select count(*) from unnest(recent) t where t > instant - interval '1 hour') >= p_max_per_hour then
    update public.report_rate_limits l set attempts = recent
     where l.owner_hash = p_owner_hash and l.action = p_action;
    return false;
  end if;
  update public.report_rate_limits l set attempts = array_append(recent, instant)
   where l.owner_hash = p_owner_hash and l.action = p_action;
  return true;
end;
$$;
revoke all on function public.consume_report_attempt(text, text, integer, integer, uuid)
  from public, anon, authenticated;
grant execute on function public.consume_report_attempt(text, text, integer, integer, uuid) to service_role;

commit;
notify pgrst, 'reload schema';
