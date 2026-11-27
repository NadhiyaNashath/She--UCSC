begin;

create table public.incident_analysis_tool_audit (
  event_id uuid primary key default gen_random_uuid(),
  audit_ref uuid not null,
  tool_name text not null check (tool_name ~ '^[a-z][a-z0-9_]{0,63}$'),
  validated_arguments jsonb check (
    validated_arguments is null
    or (
      jsonb_typeof(validated_arguments) = 'object'
      and octet_length(validated_arguments::text) <= 4096
    )
  ),
  status text not null check (status in ('started','success','empty','unavailable','rejected')),
  result_summary text not null check (
    result_summary in ('pending','found','no_result','insufficient_data','unavailable','rejected')
  ),
  latency_ms integer not null check (latency_ms between 0 and 120000),
  created_at timestamptz not null default now(),
  check (
    (status = 'started' and result_summary = 'pending')
    or (status <> 'started' and result_summary <> 'pending')
  ),
  check (
    status = 'rejected' or validated_arguments is not null
  )
);
create index incident_analysis_tool_audit_created_at_idx
  on public.incident_analysis_tool_audit (created_at);
create index incident_analysis_tool_audit_audit_ref_idx
  on public.incident_analysis_tool_audit (audit_ref);

alter table public.incident_analysis_tool_audit enable row level security;
revoke all on table public.incident_analysis_tool_audit from public, anon, authenticated;
revoke all on table public.incident_analysis_tool_audit from service_role;
grant insert, select on table public.incident_analysis_tool_audit to service_role;

-- Application credentials can append/read audit rows but cannot mutate or delete them.
revoke update, delete, truncate, references, trigger
  on table public.incident_analysis_tool_audit from service_role;

commit;
notify pgrst, 'reload schema';
