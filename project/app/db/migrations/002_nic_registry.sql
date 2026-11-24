-- Owner B: private auth-only duplicate prevention. Never join to report/domain data.
create table public.nic_registry (
  nic_hash text primary key,
  user_id uuid not null unique references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
alter table public.nic_registry enable row level security;
revoke all on public.nic_registry from anon, authenticated;
-- no policies. Only the backend (secret key) accesses this table.
grant select, insert, update, delete on public.nic_registry to service_role;
