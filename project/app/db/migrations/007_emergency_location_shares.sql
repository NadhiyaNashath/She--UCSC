-- Latest SOS position only. Shares are separate from reports and journey history.
begin;

create table public.emergency_location_shares (
    user_id uuid primary key references auth.users(id) on delete cascade,
    country text not null default 'LK',
    region text,
    share_id text not null unique check (share_id ~ '^[A-Za-z0-9_-]{43}$'),
    latitude double precision not null check (latitude between -90 and 90),
    longitude double precision not null check (longitude between -180 and 180),
    accuracy_m double precision not null check (accuracy_m between 0 and 100000),
    updated_at timestamptz not null,
    expires_at timestamptz not null,
    check (expires_at > updated_at and expires_at <= updated_at + interval '30 minutes')
);
create index emergency_location_shares_expiry on public.emergency_location_shares(expires_at);
alter table public.emergency_location_shares enable row level security;
revoke all on public.emergency_location_shares from public, anon, authenticated;
grant select on public.emergency_location_shares to authenticated;
create policy emergency_location_share_owner on public.emergency_location_shares
    for select to authenticated using ((select auth.uid()) = user_id);

-- Writes go through these bounded functions: clients cannot extend expiry,
-- choose an owner, or write another user's location through the Data API.
create function public.start_emergency_location_share(
    p_share_id text, p_latitude double precision, p_longitude double precision,
    p_accuracy_m double precision
) returns setof public.emergency_location_shares
language plpgsql security definer set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
    instant timestamptz := clock_timestamp();
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('safestep:emergency-location', 0));
    -- Recheck the time after waiting for the lock.
    instant := clock_timestamp();
    delete from public.emergency_location_shares where expires_at <= instant;
    -- Repeated starts reuse the active link without extending its deadline.
    return query update public.emergency_location_shares
        set latitude = p_latitude, longitude = p_longitude,
            accuracy_m = p_accuracy_m, updated_at = instant
        where user_id = owner_id returning *;
    if found then return; end if;
    if (select count(*) from public.emergency_location_shares) >= 1000 then
        raise sqlstate 'PT503' using message = 'Location sharing is temporarily unavailable';
    end if;
    return query insert into public.emergency_location_shares
        (user_id, share_id, latitude, longitude, accuracy_m, updated_at, expires_at)
        values (owner_id, p_share_id, p_latitude, p_longitude, p_accuracy_m,
                instant, instant + interval '30 minutes') returning *;
end;
$$;

create function public.update_emergency_location_share(
    p_share_id text, p_latitude double precision, p_longitude double precision,
    p_accuracy_m double precision
) returns setof public.emergency_location_shares
language plpgsql security definer set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
    instant timestamptz;
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('safestep:emergency-location', 0));
    instant := clock_timestamp();
    return query update public.emergency_location_shares
        set latitude = p_latitude, longitude = p_longitude,
            accuracy_m = p_accuracy_m, updated_at = instant
        where share_id = p_share_id and user_id = owner_id and expires_at > instant
        returning *;
end;
$$;

create function public.end_emergency_location_share(p_share_id text)
returns table (share_id text)
language plpgsql security definer set search_path = '' as $$
declare owner_id uuid := auth.uid();
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('safestep:emergency-location', 0));
    return query delete from public.emergency_location_shares as s
        where s.share_id = p_share_id and s.user_id = owner_id
        returning s.share_id;
end;
$$;

-- A capability read: possessing the random 32-byte token grants access until
-- expiry/revocation. Never return the owner's identity or permit public writes.
create function public.read_emergency_location_share(p_share_id text)
returns table (share_id text, latitude double precision, longitude double precision,
               accuracy_m double precision, updated_at timestamptz, expires_at timestamptz)
language sql stable security definer set search_path = '' as $$
    select s.share_id, s.latitude, s.longitude, s.accuracy_m, s.updated_at, s.expires_at
    from public.emergency_location_shares as s
    where s.share_id = p_share_id and s.expires_at > now();
$$;

revoke all on function public.start_emergency_location_share(text, double precision, double precision, double precision) from public, anon;
revoke all on function public.update_emergency_location_share(text, double precision, double precision, double precision) from public, anon;
revoke all on function public.end_emergency_location_share(text) from public, anon;
revoke all on function public.read_emergency_location_share(text) from public;
grant execute on function public.start_emergency_location_share(text, double precision, double precision, double precision) to authenticated;
grant execute on function public.update_emergency_location_share(text, double precision, double precision, double precision) to authenticated;
grant execute on function public.end_emergency_location_share(text) to authenticated;
grant execute on function public.read_emergency_location_share(text) to anon, authenticated;

commit;
