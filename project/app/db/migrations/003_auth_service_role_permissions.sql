-- Owner B: repair existing auth-table grants without recreating tables or data.
-- RLS bypass still requires explicit table privileges. No client role gains access.
grant usage on schema public to service_role;
grant select, insert, update, delete on table public.profiles, public.nic_registry to service_role;
revoke all on table public.nic_registry from public, anon, authenticated;
