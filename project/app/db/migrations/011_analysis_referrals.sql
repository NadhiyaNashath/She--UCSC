begin;

alter table public.report_analyses
  add column if not exists referral_categories text[] not null default '{}'
    check (
      cardinality(referral_categories) <= 7
      and referral_categories <@ array[
        'counseling', 'legal_aid', 'shelter', 'helpline',
        'police', 'women_bureau', 'medical'
      ]::text[]
      and array_position(referral_categories, null) is null
    ),
  add column if not exists referral_resource_ids uuid[] not null default '{}'
    check (
      cardinality(referral_resource_ids) <= 60
      and array_position(referral_resource_ids, null) is null
    ),
  add column if not exists legal_source_ids uuid[] not null default '{}'
    check (
      cardinality(legal_source_ids) <= 10
      and array_position(legal_source_ids, null) is null
    );

create or replace function public.save_report_analysis_references(
  p_report_id uuid,
  p_country text,
  p_region text,
  p_generation_token uuid,
  p_referral_categories text[],
  p_referral_resource_ids uuid[],
  p_legal_source_ids uuid[]
) returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  v_status text;
  v_row public.report_analyses%rowtype;
begin
  select r.status into v_status
    from public.reports r
   where r.id = p_report_id
     and r.country = p_country
     and r.region = p_region
     for update;
  if not found then
    raise exception 'report_not_found';
  end if;
  if v_status <> 'received' then
    raise exception 'report_withdrawn';
  end if;

  select * into v_row
    from public.report_analyses a
   where a.report_id = p_report_id
     and a.generation_token = p_generation_token
     and a.state = 'completed'
     for update;
  if not found then
    raise exception 'analysis_superseded';
  end if;

  update public.report_analyses a
     set referral_categories = coalesce(p_referral_categories, '{}'),
         referral_resource_ids = coalesce(p_referral_resource_ids, '{}'),
         legal_source_ids = coalesce(p_legal_source_ids, '{}'),
         updated_at = now()
   where a.report_id = p_report_id;

  return jsonb_build_object('saved', true);
end;
$$;

do $$
declare f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p
      join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public'
       and p.proname = 'save_report_analysis_references'
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    execute format('grant execute on function %s to service_role', f.sig);
  end loop;
end $$;

commit;
notify pgrst, 'reload schema';
