-- Apply after 018. Return only a neutral Integrity notice to the report owner.
begin;
create or replace function public.list_owned_reports(
  p_owner_hash text, p_limit integer, p_before_received_at timestamptz default null,
  p_before_id uuid default null
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare result jsonb;
begin
  if p_owner_hash is null or p_owner_hash !~ '^[0-9a-f]{64}$' or p_limit not between 2 and 51
      or p_limit is null or ((p_before_received_at is null) <> (p_before_id is null)) then
    raise exception 'repository_invalid_input';
  end if;
  select coalesce(jsonb_agg(to_jsonb(page) order by page.received_at desc,page.report_id desc), '[]'::jsonb)
    into result from (
      select r.id as report_id, r.reference_code, r.country, r.region, r.received_at,
        case when r.status = 'withdrawn' then 'withdrawn'
          when c.state = 'open' then 'escalated'
          when c.state is not null then c.state
          else 'received' end as status,
        case when r.status <> 'withdrawn' and a.state = 'completed'
          and a.severity in ('low','medium','high') then a.severity else null end as severity,
        r.redacted_source_text, a.state as analysis_state, i.state as integrity_state,
        case
          when r.status = 'withdrawn' or c.state in ('confirmed','dismissed') or i.state = 'cancelled' then null
          when c.state = 'info_requested'
            or coalesce(i.graph_result->'reasons', '[]'::jsonb) ? 'MISSING_INFORMATION'
            then 'needs_more_information'
          when 'possible_duplicate' = any(i.flags) then 'possible_duplicate'
          when c.state in ('open','in_review') or a.state in ('pending','failed')
            or i.state in ('pending','processing','partial','blocked','failed')
            or (i.state is null and a.state is null) then 'under_review'
          else null end as integrity_status
      from public.report_owners o
      join public.reports r on (r.id,r.country,r.region) = (o.report_id,o.country,o.region)
      left join public.report_analyses a on (a.report_id,a.country,a.region) = (r.id,r.country,r.region)
      left join public.report_integrity_checks i on (i.report_id,i.country,i.region) = (r.id,r.country,r.region)
      left join public.report_cases c on (c.report_id,c.country,c.region) = (r.id,r.country,r.region)
      where o.owner_hash = p_owner_hash
        and (p_before_received_at is null or (r.received_at,r.id) < (p_before_received_at,p_before_id))
      order by r.received_at desc,r.id desc limit p_limit
    ) page;
  return jsonb_build_object('items',result);
end;
$$;
revoke all on function public.list_owned_reports(text,integer,timestamptz,uuid) from public,anon,authenticated;
grant execute on function public.list_owned_reports(text,integer,timestamptz,uuid) to service_role;
commit;
notify pgrst, 'reload schema';
