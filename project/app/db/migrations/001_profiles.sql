-- Owner B: focused auth migration; coordinate before applying to a shared DB.
create table public.profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  country text not null default 'LK',
  region text,
  nic_verified_at timestamptz,
  created_at timestamptz not null default now()
);
alter table public.profiles enable row level security;
-- RLS bypass does not replace table privileges for the backend role.
grant select, insert, update, delete on public.profiles to service_role;
create policy "own profile read" on public.profiles for select using (auth.uid() = id);
create policy "own profile update" on public.profiles for update using (auth.uid() = id)
  with check (auth.uid() = id);
-- no insert policy: only the backend (secret key) inserts.

-- Shared rolling-hour limiter: one bounded row per active IP hash, no NIC.
create table public.signup_rate_limits (
  ip_hash text primary key,
  attempts timestamptz[] not null default '{}'
);
alter table public.signup_rate_limits enable row level security;
revoke all on public.signup_rate_limits from anon, authenticated;
grant select, insert, update, delete on public.signup_rate_limits to service_role;

create or replace function public.consume_signup_attempt(ip_hash text, max_attempts integer)
returns boolean
language plpgsql
security invoker
set search_path = ''
as $$
declare
  recent timestamptz[];
  instant timestamptz := clock_timestamp();
begin
  if $2 < 1 then
    return false;
  end if;
  -- Serialize contenders across API processes before reading/updating this row.
  -- The INSERT target is a column name. Use the named constraint below to avoid
  -- confusing the ip_hash parameter with the column in an ON CONFLICT expression.
  insert into public.signup_rate_limits as limits (ip_hash) values ($1)
    on conflict on constraint signup_rate_limits_pkey do nothing;
  select array(select t from unnest(limits.attempts) t
               where t > instant - interval '1 hour')
    into recent from public.signup_rate_limits limits where limits.ip_hash = $1 for update;
  if cardinality(recent) >= $2 then
    return false;
  end if;
  update public.signup_rate_limits limits set attempts = array_append(recent, instant)
    where limits.ip_hash = $1;
  return true;
end;
$$;
revoke all on function public.consume_signup_attempt(text, integer) from public, anon, authenticated;
grant execute on function public.consume_signup_attempt(text, integer) to service_role;
-- B/operations: periodically purge inactive buckets outside the signup transaction:
-- delete from public.signup_rate_limits
-- where attempts[array_length(attempts, 1)] < now() - interval '1 day';
