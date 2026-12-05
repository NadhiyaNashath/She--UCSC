-- Development SQL smoke test AFTER migration 021. All changes roll back.
begin;
do $$
declare
  owner text := encode(sha256(gen_random_uuid()::text::bytea), 'hex');
  other text := encode(sha256(gen_random_uuid()::text::bytea), 'hex');
  used_key uuid := gen_random_uuid();
begin
  if has_function_privilege('authenticated', 'public.consume_report_attempt(text,text,integer,integer,uuid)', 'EXECUTE')
      or has_function_privilege('anon', 'public.consume_report_attempt(text,text,integer,integer,uuid)', 'EXECUTE')
      or has_table_privilege('authenticated', 'public.report_rate_limits', 'SELECT')
      or has_table_privilege('anon', 'public.report_rate_limits', 'SELECT') then
    raise exception 'report_limits_not_private';
  end if;

  -- Hourly limit: 2 per hour, 3 per day.
  if not public.consume_report_attempt(owner, 'create', 2, 3) then raise exception 'first_refused'; end if;
  if not public.consume_report_attempt(owner, 'create', 2, 3) then raise exception 'second_refused'; end if;
  if public.consume_report_attempt(owner, 'create', 2, 3) then raise exception 'hour_limit_not_enforced'; end if;
  -- A refusal is not counted, and actions and owners are separate.
  if (select cardinality(attempts) from public.report_rate_limits where owner_hash = owner and action = 'create') <> 2 then
    raise exception 'refusal_counted';
  end if;
  if not public.consume_report_attempt(owner, 'prepare', 2, 3) then raise exception 'actions_not_separate'; end if;
  if not public.consume_report_attempt(other, 'create', 2, 3) then raise exception 'owners_not_separate'; end if;

  -- An hour later: the hourly window is free again, but the daily limit still counts.
  update public.report_rate_limits set attempts = array[now() - interval '2 hours', now() - interval '90 minutes']
   where owner_hash = owner and action = 'create';
  if not public.consume_report_attempt(owner, 'create', 2, 3) then raise exception 'hour_window_not_rolling'; end if;
  if public.consume_report_attempt(owner, 'create', 2, 3) then raise exception 'day_limit_not_enforced'; end if;

  -- Attempts older than a day are dropped.
  update public.report_rate_limits set attempts = array[now() - interval '25 hours', now() - interval '26 hours',
    now() - interval '27 hours'] where owner_hash = owner and action = 'create';
  if not public.consume_report_attempt(owner, 'create', 2, 3) then raise exception 'day_window_not_rolling'; end if;
  if (select cardinality(attempts) from public.report_rate_limits where owner_hash = owner and action = 'create') <> 1 then
    raise exception 'old_attempts_kept';
  end if;

  -- A create retried with a key this owner already used is allowed and not counted, even at the limit.
  update public.report_rate_limits set attempts = array[now(), now(), now()]
   where owner_hash = owner and action = 'create';
  insert into public.report_idempotency_keys (idempotency_key, owner_hash, operation_kind, target_id, country,
    region, payload_digest, expires_at)
  values (used_key, owner, 'create', gen_random_uuid(), 'lk', 'western', repeat('0', 64), now() + interval '1 day');
  if not public.consume_report_attempt(owner, 'create', 2, 3, used_key) then raise exception 'retry_refused'; end if;
  if public.consume_report_attempt(owner, 'create', 2, 3, gen_random_uuid()) then raise exception 'new_key_not_limited'; end if;
  -- The key belongs to owner, not other: other (one attempt already) is still limited.
  if public.consume_report_attempt(other, 'create', 1, 1, used_key) then
    raise exception 'another_owners_key_bypassed_limit';
  end if;

  -- Invalid input is refused.
  if public.consume_report_attempt('not-a-hash', 'create', 2, 3)
      or public.consume_report_attempt(owner, 'delete', 2, 3)
      or public.consume_report_attempt(owner, 'create', 0, 3) then
    raise exception 'invalid_input_accepted';
  end if;
end;
$$;
rollback;
