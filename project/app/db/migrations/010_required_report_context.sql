-- Required pre-submit time/streetlight follow-ups. Apply after reporting 004/005.
-- Reuses report creation/consent/idempotency; no existing report text is rewritten.
begin;
alter table public.report_preparations add column integrity_context jsonb;

create function public.report_context_period(p_clock time) returns text
language sql immutable set search_path = '' as $$
  select case when p_clock < time '05:00' then 'late_night'
    when p_clock < time '12:00' then 'morning' when p_clock < time '17:00' then 'afternoon'
    when p_clock < time '21:00' then 'evening' else 'night' end;
$$;
create function public.report_context_ok(c jsonb) returns boolean
language sql immutable set search_path = '' as $$
  select coalesce(jsonb_typeof(c) = 'object' and octet_length(c::text) <= 512
    and c ?& array['status','clock_time','period','street_lighting']
    and (c - array['status','clock_time','period','street_lighting']) = '{}'::jsonb
    and c->>'status' in ('assessed','unavailable')
    and (c->>'clock_time' is null or c->>'clock_time' ~ '^(0[0-9]|1[0-9]|2[0-3]):[0-5][0-9]$')
    and (c->>'period' is null or c->>'period' in ('morning','afternoon','evening','night','late_night'))
    and (c->>'street_lighting' is null or c->>'street_lighting' in ('working','dim','off_or_broken','no_streetlights'))
    and (c->>'status' <> 'unavailable' or (c->>'clock_time' is null and c->>'period' is null and c->>'street_lighting' is null))
    and case when c->>'clock_time' ~ '^(0[0-9]|1[0-9]|2[0-3]):[0-5][0-9]$'
      then c->>'period' = public.report_context_period((c->>'clock_time')::time)
      else c->>'clock_time' is null end, false);
$$;
alter table public.report_preparations add constraint preparations_context_valid
  check (integrity_context is null or public.report_context_ok(integrity_context));

create table public.report_context_details (
  report_id uuid primary key,
  country text not null,
  region text not null,
  assessment jsonb not null check (public.report_context_ok(assessment)),
  time_source text not null check (time_source in ('description','answer')),
  lighting_required boolean not null,
  street_lighting text check (street_lighting in ('working','dim','off_or_broken','no_streetlights')),
  lighting_source text not null check (lighting_source in ('description','answer','not_required')),
  created_at timestamptz not null default now(),
  foreign key (report_id,country,region) references public.reports(id,country,region) on delete cascade,
  check (not lighting_required or street_lighting is not null),
  check ((lighting_source = 'not_required') = (street_lighting is null))
);
alter table public.report_context_details enable row level security;
revoke all on public.report_context_details from public, anon, authenticated;
grant select,insert,delete on public.report_context_details to service_role;
create trigger report_context_append_only before update on public.report_context_details
  for each row execute function public.report_forbid_update();

create function public.publish_report_preparation_with_context(
  p_owner_hash text, p_country text, p_region text, p_draft_id uuid, p_operation_id uuid,
  p_generation bigint, p_lease_token uuid, p_source_revision integer, p_input_method text,
  p_redacted_source text, p_english_text text, p_language text, p_language_source text,
  p_translation_status text, p_location_kind text, p_district_id text, p_grid_id text,
  p_centroid_latitude double precision, p_centroid_longitude double precision,
  p_resolution_m integer, p_ttl_seconds integer, p_context jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare result jsonb;
begin
  if not public.report_context_ok(p_context) then raise exception 'follow_up_required'; end if;
  result := public.publish_report_preparation(p_owner_hash,p_country,p_region,p_draft_id,p_operation_id,
    p_generation,p_lease_token,p_source_revision,p_input_method,p_redacted_source,p_english_text,
    p_language,p_language_source,p_translation_status,p_location_kind,p_district_id,p_grid_id,
    p_centroid_latitude,p_centroid_longitude,p_resolution_m,p_ttl_seconds);
  update public.report_preparations set integrity_context = p_context
    where id = (result->>'preparation_id')::uuid and owner_hash = p_owner_hash
      and country = p_country and region = p_region;
  return result;
end;
$$;

create function public.create_report_with_context(
  p_owner_hash text, p_country text, p_region text, p_preparation_id uuid,
  p_idempotency_key uuid, p_payload_digest text, p_source_revision integer,
  p_subject text, p_time_period text, p_incident_date date, p_incident_clock_time time,
  p_incident_timezone text, p_share_identity boolean, p_notice_version text, p_notice_locale text,
  p_user_id uuid, p_reference_code text, p_street_lighting text
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  c jsonb; result jsonb; v_clock time; v_period text; v_light text; v_required boolean;
  v_time_source text; v_light_source text; v_zone text;
begin
  -- Do not reverse the existing function's draft/preparation lock order.
  select coalesce(integrity_context, '{"status":"unavailable","clock_time":null,"period":null,"street_lighting":null}'::jsonb)
    into c from public.report_preparations where id = p_preparation_id and owner_hash = p_owner_hash
      and country = p_country and region = p_region;
  if found then
    v_clock := coalesce((c->>'clock_time')::time, p_incident_clock_time);
    v_period := case when v_clock is not null then public.report_context_period(v_clock)
      else coalesce(c->>'period',p_time_period) end;
    if v_period is null or v_period not in ('morning','afternoon','evening','night','late_night') then
      raise exception 'follow_up_required';
    end if;
    -- 18:00 inclusive to 06:00 exclusive. An exact time overrides period words.
    v_required := case when v_clock is not null then v_clock >= time '18:00' or v_clock < time '06:00'
      else v_period in ('evening','night','late_night') end;
    v_time_source := case when c->>'period' is not null then 'description' else 'answer' end;
    v_light := coalesce(c->>'street_lighting', p_street_lighting);
    if v_light is not null and v_light not in ('working','dim','off_or_broken','no_streetlights') then
      raise exception 'follow_up_required';
    end if;
    if v_required and v_light is null then raise exception 'follow_up_required'; end if;
    if not v_required then v_light := null; end if;
    v_light_source := case when not v_required then 'not_required'
      when c->>'street_lighting' is not null then 'description' else 'answer' end;
    v_zone := case when v_clock is null then null else coalesce(p_incident_timezone,'Asia/Colombo') end;
  else
    -- No preparation means only replay/error is possible in the existing RPC.
    -- Preserve replay of a consumed preparation; never recreate it or its answers.
    v_clock := p_incident_clock_time; v_period := p_time_period; v_zone := p_incident_timezone;
  end if;
  result := public.create_report_from_preparation(p_owner_hash,p_country,p_region,p_preparation_id,
    p_idempotency_key,p_payload_digest,p_source_revision,p_subject,v_period,p_incident_date,v_clock,
    v_zone,p_share_identity,p_notice_version,p_notice_locale,p_user_id,p_reference_code);
  if (result->>'created')::boolean then
    insert into public.report_context_details(report_id,country,region,assessment,time_source,
      lighting_required,street_lighting,lighting_source)
    values ((result->>'report_id')::uuid,p_country,p_region,c,v_time_source,v_required,v_light,v_light_source);
  end if;
  return result;
end;
$$;

-- Functions are backend-only; the app cannot supply its own extraction result.
revoke all on function public.report_context_period(time) from public,anon,authenticated;
revoke all on function public.report_context_ok(jsonb) from public,anon,authenticated;
revoke all on function public.publish_report_preparation_with_context(text,text,text,uuid,uuid,bigint,uuid,integer,text,text,text,text,text,text,text,text,text,double precision,double precision,integer,integer,jsonb) from public,anon,authenticated;
revoke all on function public.create_report_with_context(text,text,text,uuid,uuid,text,integer,text,text,date,time,text,boolean,text,text,uuid,text,text) from public,anon,authenticated;
grant execute on function public.report_context_period(time),public.report_context_ok(jsonb) to service_role;
grant execute on function public.publish_report_preparation_with_context(text,text,text,uuid,uuid,bigint,uuid,integer,text,text,text,text,text,text,text,text,text,double precision,double precision,integer,integer,jsonb) to service_role;
grant execute on function public.create_report_with_context(text,text,text,uuid,uuid,text,integer,text,text,date,time,text,boolean,text,text,uuid,text,text) to service_role;
commit;
notify pgrst, 'reload schema';
