-- Edit, remove and make-primary for emergency contacts. Apply once, after 006.
-- Authenticated users still cannot update or delete rows directly: these
-- functions do it for auth.uid() only, so slot 0 (the primary contact) is never
-- left empty while other contacts remain.
begin;

-- Checked at the end of each statement, so two contacts can swap slots.
alter table public.emergency_contacts
    drop constraint emergency_contacts_user_id_slot_key,
    add constraint emergency_contacts_user_id_slot_key
        unique (user_id, slot) deferrable initially immediate;

create function public.update_emergency_contact(
    p_id uuid, p_name text, p_phone text, p_relationship text default null
) returns setof public.emergency_contacts
language plpgsql security definer set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    return query update public.emergency_contacts as c
        set name = btrim(p_name), phone = p_phone, relationship = p_relationship
        where c.id = p_id and c.user_id = owner_id
        returning c.*;
end;
$$;

-- Returns the removed row, or nothing if the caller has no such contact.
create function public.remove_emergency_contact(p_id uuid)
returns setof public.emergency_contacts
language plpgsql security definer set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
    removed public.emergency_contacts;
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    -- The same per-user lock as add_emergency_contact.
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(owner_id::text, 0));
    delete from public.emergency_contacts as c
        where c.id = p_id and c.user_id = owner_id
        returning c.* into removed;
    if removed.id is null then
        return;
    end if;
    if removed.slot = 0 then
        update public.emergency_contacts as c set slot = 0
            where c.id = (
                select n.id from public.emergency_contacts as n
                where n.user_id = owner_id order by n.slot limit 1
            );
    end if;
    return next removed;
end;
$$;

-- Swaps the chosen contact with the current primary one.
create function public.make_primary_emergency_contact(p_id uuid)
returns setof public.emergency_contacts
language plpgsql security definer set search_path = '' as $$
declare
    owner_id uuid := auth.uid();
    old_slot smallint;
begin
    if owner_id is null then
        raise insufficient_privilege using message = 'Authentication required';
    end if;
    perform pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended(owner_id::text, 0));
    select c.slot into old_slot from public.emergency_contacts as c
        where c.id = p_id and c.user_id = owner_id;
    if old_slot is null then
        return;
    end if;
    if old_slot <> 0 then
        update public.emergency_contacts as c
            set slot = case when c.id = p_id then 0 else old_slot end
            where c.user_id = owner_id and (c.id = p_id or c.slot = 0);
    end if;
    return query select c.* from public.emergency_contacts as c where c.id = p_id;
end;
$$;

revoke all on function public.update_emergency_contact(uuid, text, text, text) from public, anon;
revoke all on function public.remove_emergency_contact(uuid) from public, anon;
revoke all on function public.make_primary_emergency_contact(uuid) from public, anon;
grant execute on function public.update_emergency_contact(uuid, text, text, text) to authenticated;
grant execute on function public.remove_emergency_contact(uuid) to authenticated;
grant execute on function public.make_primary_emergency_contact(uuid) to authenticated;

commit;
