begin;

create or replace function public.report_idem_lookup(
  p_owner_hash text, p_country text, p_region text, p_kind text,
  p_target uuid, p_key uuid, p_digest text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare v public.report_idempotency_keys%rowtype;
begin
  select * into v from public.report_idempotency_keys k
   where k.owner_hash = p_owner_hash and k.country = p_country and k.region = p_region
     and k.operation_kind = p_kind and k.target_id = p_target and k.idempotency_key = p_key;
  if not found then return null; end if;
  if v.expires_at <= now() then
    delete from public.report_idempotency_keys k where k.id = v.id;
    return null;
  end if;
  if v.payload_digest <> p_digest then raise exception 'idempotency_conflict'; end if;
  return jsonb_build_object('result_kind', v.result_kind, 'result_id', v.result_id, 'http_status', v.http_status);
end;
$$;

create or replace function public.report_idem_store(
  p_owner_hash text, p_country text, p_region text, p_kind text, p_target uuid, p_key uuid,
  p_digest text, p_result_kind text, p_result_id uuid, p_http_status smallint
) returns void language sql security invoker set search_path = ''
as $$
  insert into public.report_idempotency_keys
    (idempotency_key, owner_hash, operation_kind, target_id, country, region, payload_digest,
     result_kind, result_id, http_status, expires_at)
  values (p_key, p_owner_hash, p_kind, p_target, p_country, p_region, p_digest,
          p_result_kind, p_result_id, p_http_status, now() + interval '24 hours');
$$;

-- 1. Accept a prepare operation: bumps generation, retires older ready content ---------------
create or replace function public.accept_prepare_operation(
  p_owner_hash text, p_country text, p_region text, p_draft_id uuid,
  p_operation_id uuid, p_source_revision integer, p_lease_seconds integer default 60
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_claim public.report_operation_claims%rowtype;
  v_state public.report_draft_state%rowtype;
  v_rows integer;
  v_gen bigint;
begin
  select * into v_claim from public.report_operation_claims c
   where c.owner_hash = p_owner_hash and c.country = p_country and c.region = p_region
     and c.operation_id = p_operation_id;
  if found then
    if v_claim.operation_kind <> 'prepare' or v_claim.draft_id <> p_draft_id then
      raise exception 'operation_conflict';
    end if;
    return jsonb_build_object('state', v_claim.state, 'generation', v_claim.generation,
      'lease_token', v_claim.lease_token, 'result_id', v_claim.result_id, 'replayed', true);
  end if;

  if exists (select 1 from public.report_submission_bindings b
              where b.owner_hash = p_owner_hash and b.draft_id = p_draft_id)
     or exists (select 1 from public.report_deletion_tombstones t
                 where t.owner_hash = p_owner_hash and t.draft_id = p_draft_id and t.expires_at > now()) then
    raise exception 'draft_already_submitted';
  end if;

  insert into public.report_draft_state
    (owner_hash, draft_id, country, region, latest_source_revision, generation, expires_at)
  values (p_owner_hash, p_draft_id, p_country, p_region, p_source_revision, 1, now() + interval '24 hours')
  on conflict on constraint report_draft_state_pkey do nothing;
  get diagnostics v_rows = row_count;

  select * into v_state from public.report_draft_state s
   where s.owner_hash = p_owner_hash and s.draft_id = p_draft_id
     and s.country = p_country and s.region = p_region for update;

  if v_rows = 1 then
    v_gen := 1;
  else
    if p_source_revision < v_state.latest_source_revision then raise exception 'revision_regressed'; end if;
    v_gen := v_state.generation + 1;
  end if;

  update public.report_draft_state s
     set latest_source_revision = p_source_revision, generation = v_gen,
         current_preparation_id = null, updated_at = now(), expires_at = now() + interval '24 hours'
   where s.owner_hash = p_owner_hash and s.draft_id = p_draft_id
     and s.country = p_country and s.region = p_region;

  delete from public.report_preparations p
   where p.owner_hash = p_owner_hash and p.draft_id = p_draft_id
     and p.country = p_country and p.region = p_region;

  update public.report_operation_claims c set state = 'superseded'
   where c.owner_hash = p_owner_hash and c.draft_id = p_draft_id and c.country = p_country
     and c.region = p_region and c.operation_kind = 'prepare' and c.state = 'in_progress';

  insert into public.report_operation_claims
    (operation_id, operation_kind, owner_hash, draft_id, country, region, generation,
     lease_expires_at, expires_at)
  values (p_operation_id, 'prepare', p_owner_hash, p_draft_id, p_country, p_region, v_gen,
          now() + make_interval(secs => p_lease_seconds), now() + interval '24 hours')
  returning * into v_claim;

  return jsonb_build_object('state', v_claim.state, 'generation', v_gen,
    'lease_token', v_claim.lease_token, 'replayed', false);
end;
$$;

-- 2. Publish a ready preparation (only the newest generation may) ----------------------------
create or replace function public.publish_report_preparation(
  p_owner_hash text, p_country text, p_region text, p_draft_id uuid, p_operation_id uuid,
  p_generation bigint, p_lease_token uuid, p_source_revision integer, p_input_method text,
  p_redacted_source text, p_english_text text, p_language text, p_language_source text,
  p_translation_status text, p_location_kind text, p_district_id text, p_grid_id text,
  p_centroid_latitude double precision, p_centroid_longitude double precision,
  p_resolution_m integer, p_ttl_seconds integer default 86400
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_state public.report_draft_state%rowtype;
  v_claim public.report_operation_claims%rowtype;
  v_prep_id uuid;
  v_expires timestamptz;
begin
  if p_ttl_seconds < 60 or p_ttl_seconds > 86400 then raise exception 'invalid_ttl'; end if;

  select * into v_state from public.report_draft_state s
   where s.owner_hash = p_owner_hash and s.draft_id = p_draft_id
     and s.country = p_country and s.region = p_region for update;
  if not found then raise exception 'operation_superseded'; end if;

  select * into v_claim from public.report_operation_claims c
   where c.owner_hash = p_owner_hash and c.country = p_country and c.region = p_region
     and c.operation_id = p_operation_id for update;
  if not found or v_claim.operation_kind <> 'prepare' or v_claim.draft_id <> p_draft_id
     or v_claim.state <> 'in_progress' or v_claim.lease_token <> p_lease_token then
    raise exception 'operation_superseded';
  end if;
  if v_claim.lease_expires_at <= now() then raise exception 'lease_expired'; end if;
  if v_claim.generation <> p_generation or v_state.generation <> p_generation
     or v_state.latest_source_revision <> p_source_revision then
    raise exception 'operation_superseded';
  end if;

  v_expires := now() + make_interval(secs => p_ttl_seconds);
  insert into public.report_preparations
    (draft_id, operation_id, owner_hash, country, region, source_revision, generation, input_method,
     redacted_source_text, english_text, language, language_source, translation_status,
     location_kind, district_id, grid_id, centroid_latitude, centroid_longitude, resolution_m, expires_at)
  values (p_draft_id, p_operation_id, p_owner_hash, p_country, p_region, p_source_revision, p_generation,
          p_input_method, p_redacted_source, p_english_text, p_language, p_language_source,
          p_translation_status, p_location_kind, p_district_id, p_grid_id, p_centroid_latitude,
          p_centroid_longitude, p_resolution_m, v_expires)
  returning id into v_prep_id;

  update public.report_draft_state s set current_preparation_id = v_prep_id, updated_at = now()
   where s.owner_hash = p_owner_hash and s.draft_id = p_draft_id
     and s.country = p_country and s.region = p_region;
  update public.report_operation_claims c set state = 'completed', result_id = v_prep_id
   where c.owner_hash = p_owner_hash and c.country = p_country and c.region = p_region
     and c.operation_id = p_operation_id;

  return jsonb_build_object('preparation_id', v_prep_id, 'expires_at', v_expires);
end;
$$;

-- 3. Create a report from a preparation (exactly once) ------------------------------------------------
create or replace function public.create_report_from_preparation(
  p_owner_hash text, p_country text, p_region text, p_preparation_id uuid,
  p_idempotency_key uuid, p_payload_digest text, p_source_revision integer,
  p_subject text, p_time_period text, p_incident_date date, p_incident_clock_time time,
  p_incident_timezone text, p_share_identity boolean, p_notice_version text, p_notice_locale text,
  p_user_id uuid, p_reference_code text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_draft uuid;
  v_replay jsonb;
  v_ref text;
  v_state public.report_draft_state%rowtype;
  v_prep public.report_preparations%rowtype;
  v_report_id uuid;
  v_consent_id uuid;
begin
  if p_share_identity and p_user_id is null then raise exception 'identity_user_required'; end if;

  select p.draft_id into v_draft from public.report_preparations p
   where p.id = p_preparation_id and p.owner_hash = p_owner_hash
     and p.country = p_country and p.region = p_region;
  if v_draft is null then
    select b.draft_id into v_draft from public.report_submission_bindings b
     where b.preparation_id = p_preparation_id and b.owner_hash = p_owner_hash
       and b.country = p_country and b.region = p_region;
  end if;
  if v_draft is null then
    if exists (select 1 from public.report_deletion_tombstones t
                where t.preparation_id = p_preparation_id and t.owner_hash = p_owner_hash) then
      raise exception 'preparation_used';
    end if;
    raise exception 'preparation_not_found';
  end if;

  v_replay := public.report_idem_lookup(p_owner_hash, p_country, p_region, 'create', v_draft,
                                        p_idempotency_key, p_payload_digest);
  if v_replay is not null then
    select r.reference_code into v_ref from public.reports r where r.id = (v_replay ->> 'result_id')::uuid;
    if v_ref is null then raise exception 'report_not_found'; end if;
    return jsonb_build_object('report_id', v_replay ->> 'result_id', 'reference_code', v_ref, 'created', false);
  end if;

  select * into v_state from public.report_draft_state s
   where s.owner_hash = p_owner_hash and s.draft_id = v_draft
     and s.country = p_country and s.region = p_region for update;
  if not found then raise exception 'preparation_not_found'; end if;

  v_replay := public.report_idem_lookup(p_owner_hash, p_country, p_region, 'create', v_draft,
                                        p_idempotency_key, p_payload_digest);
  if v_replay is not null then
    select r.reference_code into v_ref from public.reports r where r.id = (v_replay ->> 'result_id')::uuid;
    if v_ref is null then raise exception 'report_not_found'; end if;
    return jsonb_build_object('report_id', v_replay ->> 'result_id', 'reference_code', v_ref, 'created', false);
  end if;

  if exists (select 1 from public.report_submission_bindings b
              where b.owner_hash = p_owner_hash and b.draft_id = v_draft) then
    raise exception 'preparation_used';
  end if;

  select * into v_prep from public.report_preparations p
   where p.id = p_preparation_id and p.owner_hash = p_owner_hash for update;
  if not found then raise exception 'preparation_not_found'; end if;
  if v_state.current_preparation_id is distinct from v_prep.id then raise exception 'preparation_stale'; end if;
  if v_prep.expires_at <= now() then raise exception 'preparation_expired'; end if;
  if v_prep.source_revision <> p_source_revision then raise exception 'preparation_stale'; end if;

  insert into public.reports
    (reference_code, country, region, source_revision, input_method, subject, redacted_source_text,
     english_text, language, language_source, translation_status, time_period, incident_date,
     incident_clock_time, incident_timezone, location_kind, district_id, grid_id,
     centroid_latitude, centroid_longitude, resolution_m)
  values (p_reference_code, v_prep.country, v_prep.region, v_prep.source_revision, v_prep.input_method,
          p_subject, v_prep.redacted_source_text, v_prep.english_text, v_prep.language,
          v_prep.language_source, v_prep.translation_status, p_time_period, p_incident_date,
          p_incident_clock_time, p_incident_timezone, v_prep.location_kind, v_prep.district_id,
          v_prep.grid_id, v_prep.centroid_latitude, v_prep.centroid_longitude, v_prep.resolution_m)
  returning id into v_report_id;

  insert into public.report_owners (report_id, owner_hash, country, region)
    values (v_report_id, p_owner_hash, p_country, p_region);
  insert into public.report_consents
    (report_id, country, region, decision_number, choice, consent_notice_version, notice_locale, provenance)
    values (v_report_id, p_country, p_region, 1,
            case when p_share_identity then 'share_identity' else 'anonymous' end,
            p_notice_version, p_notice_locale, 'create')
    returning id into v_consent_id;
  if p_share_identity then
    insert into public.reporter_identities (report_id, user_id, consent_id, country, region)
      values (v_report_id, p_user_id, v_consent_id, p_country, p_region);
  end if;
  insert into public.report_submission_bindings (report_id, owner_hash, draft_id, preparation_id, country, region)
    values (v_report_id, p_owner_hash, v_draft, p_preparation_id, p_country, p_region);

  delete from public.report_preparations p
   where p.owner_hash = p_owner_hash and p.draft_id = v_draft and p.country = p_country and p.region = p_region;

  perform public.report_idem_store(p_owner_hash, p_country, p_region, 'create', v_draft,
            p_idempotency_key, p_payload_digest, 'report', v_report_id, 201::smallint);

  return jsonb_build_object('report_id', v_report_id, 'reference_code', p_reference_code, 'created', true);
end;
$$;

-- 4. Change or revoke identity-sharing consent ------------------------------------------------------------
create or replace function public.update_report_consent(
  p_owner_hash text, p_country text, p_region text, p_report_id uuid, p_idempotency_key uuid,
  p_payload_digest text, p_share_identity boolean, p_notice_version text, p_notice_locale text,
  p_user_id uuid
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_replay jsonb;
  v_report public.reports%rowtype;
  v_consent_id uuid;
begin
  v_replay := public.report_idem_lookup(p_owner_hash, p_country, p_region, 'consent', p_report_id,
                                        p_idempotency_key, p_payload_digest);
  if v_replay is not null then
    return jsonb_build_object('consent_id', v_replay -> 'result_id', 'replayed', true);
  end if;
  if p_share_identity and p_user_id is null then raise exception 'identity_user_required'; end if;

  select r.* into v_report from public.reports r
    join public.report_owners o on o.report_id = r.id
   where r.id = p_report_id and r.country = p_country and r.region = p_region
     and o.owner_hash = p_owner_hash for update of r;
  if not found then raise exception 'report_not_found'; end if;
  if v_report.status = 'withdrawn' and p_share_identity then raise exception 'report_withdrawn'; end if;

  insert into public.report_consents
    (report_id, country, region, decision_number, choice, consent_notice_version, notice_locale, provenance)
  values (p_report_id, p_country, p_region,
          (select coalesce(max(c.decision_number), 0) + 1 from public.report_consents c where c.report_id = p_report_id),
          case when p_share_identity then 'share_identity' else 'anonymous' end,
          p_notice_version, p_notice_locale, 'user_change')
  returning id into v_consent_id;

  delete from public.reporter_identities i where i.report_id = p_report_id;
  if p_share_identity then
    insert into public.reporter_identities (report_id, user_id, consent_id, country, region)
      values (p_report_id, p_user_id, v_consent_id, p_country, p_region);
  end if;

  perform public.report_idem_store(p_owner_hash, p_country, p_region, 'consent', p_report_id,
            p_idempotency_key, p_payload_digest, 'consent', v_consent_id, 200::smallint);
  return jsonb_build_object('consent_id', v_consent_id, 'replayed', false);
end;
$$;

-- 5. Add details or follow-up answers ---------------------------------------------------------------------------
create or replace function public.add_report_addition(
  p_owner_hash text, p_country text, p_region text, p_report_id uuid, p_idempotency_key uuid,
  p_payload_digest text, p_kind text, p_question_set_id uuid, p_payload jsonb
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_op text := case when p_kind = 'tap_details' then 'details' else 'followup_answers' end;
  v_replay jsonb;
  v_report public.reports%rowtype;
  v_fu public.report_followups%rowtype;
  v_id uuid;
begin
  v_replay := public.report_idem_lookup(p_owner_hash, p_country, p_region, v_op, p_report_id,
                                        p_idempotency_key, p_payload_digest);
  if v_replay is not null then
    return jsonb_build_object('addition_id', v_replay -> 'result_id', 'created', false);
  end if;

  select r.* into v_report from public.reports r
    join public.report_owners o on o.report_id = r.id
   where r.id = p_report_id and r.country = p_country and r.region = p_region
     and o.owner_hash = p_owner_hash for update of r;
  if not found then raise exception 'report_not_found'; end if;
  if v_report.status <> 'received' then raise exception 'report_withdrawn'; end if;

  if p_kind <> 'tap_details' then
    select * into v_fu from public.report_followups f
     where f.id = p_question_set_id and f.report_id = p_report_id for update;
    if not found then raise exception 'question_set_not_found'; end if;
    if v_fu.state <> 'ready' then raise exception 'question_set_closed'; end if;
    if (p_payload ->> 'round')::integer <> v_fu.round then raise exception 'question_set_mismatch'; end if;
    update public.report_followups f
       set state = case when p_kind = 'followup_answers' then 'answered' else 'skipped' end,
           closed_at = now(), updated_at = now()
     where f.id = v_fu.id;
  end if;

  insert into public.report_additions (report_id, country, region, kind, question_set_id, payload)
    values (p_report_id, p_country, p_region, p_kind,
            case when p_kind = 'tap_details' then null else p_question_set_id end, p_payload)
    returning id into v_id;

  perform public.report_idem_store(p_owner_hash, p_country, p_region, v_op, p_report_id,
            p_idempotency_key, p_payload_digest, 'addition', v_id, 201::smallint);
  return jsonb_build_object('addition_id', v_id, 'created', true);
end;
$$;

-- 6. Withdraw -----------------------------------------------------------------------------------------------------------
create or replace function public.withdraw_report(
  p_owner_hash text, p_country text, p_region text, p_report_id uuid, p_idempotency_key uuid,
  p_payload_digest text, p_notice_version text, p_notice_locale text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_replay jsonb;
  v_report public.reports%rowtype;
begin
  v_replay := public.report_idem_lookup(p_owner_hash, p_country, p_region, 'withdraw', p_report_id,
                                        p_idempotency_key, p_payload_digest);
  if v_replay is not null then return jsonb_build_object('withdrawn', true, 'replayed', true); end if;

  select r.* into v_report from public.reports r
    join public.report_owners o on o.report_id = r.id
   where r.id = p_report_id and r.country = p_country and r.region = p_region
     and o.owner_hash = p_owner_hash for update of r;
  if not found then raise exception 'report_not_found'; end if;

  if v_report.status = 'received' then
    update public.reports r set status = 'withdrawn', withdrawn_at = now() where r.id = p_report_id;
    insert into public.report_consents
      (report_id, country, region, decision_number, choice, consent_notice_version, notice_locale, provenance)
    values (p_report_id, p_country, p_region,
            (select coalesce(max(c.decision_number), 0) + 1 from public.report_consents c where c.report_id = p_report_id),
            'anonymous', p_notice_version, p_notice_locale, 'withdrawal');
    delete from public.reporter_identities i where i.report_id = p_report_id;
    update public.report_followups f
       set state = 'cancelled', questions = '[]'::jsonb, closed_at = now(), updated_at = now(),
           generation_token = gen_random_uuid()
     where f.report_id = p_report_id and f.state in ('pending','ready','unavailable');
    if v_report.location_kind is not null then
      insert into public.report_outbox (event_type, country, region, report_id, grid_id, district_id)
      values (case when v_report.location_kind = 'coarse_point' then 'hotspot_invalidate'
                   else 'district_total_invalidate' end,
              p_country, p_region, p_report_id, v_report.grid_id, v_report.district_id);
    end if;
  end if;

  perform public.report_idem_store(p_owner_hash, p_country, p_region, 'withdraw', p_report_id,
            p_idempotency_key, p_payload_digest, 'none', null, 200::smallint);
  return jsonb_build_object('withdrawn', true, 'replayed', false);
end;
$$;

-- 7. Delete (hard delete plus a minimal tombstone) ---------------------------------------------------------------------
create or replace function public.delete_report(
  p_owner_hash text, p_country text, p_region text, p_report_id uuid, p_idempotency_key uuid,
  p_payload_digest text
) returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare
  v_replay jsonb;
  v_report public.reports%rowtype;
  v_draft uuid;
  v_prep uuid;
begin
  v_replay := public.report_idem_lookup(p_owner_hash, p_country, p_region, 'delete', p_report_id,
                                        p_idempotency_key, p_payload_digest);
  if v_replay is not null then return jsonb_build_object('deleted', true, 'replayed', true); end if;

  select r.* into v_report from public.reports r
    join public.report_owners o on o.report_id = r.id
   where r.id = p_report_id and r.country = p_country and r.region = p_region
     and o.owner_hash = p_owner_hash for update of r;
  if not found then raise exception 'report_not_found'; end if;

  select b.draft_id, b.preparation_id into v_draft, v_prep
    from public.report_submission_bindings b where b.report_id = p_report_id;
  if v_draft is not null then
    insert into public.report_deletion_tombstones (owner_hash, draft_id, preparation_id, country, region, expires_at)
      values (p_owner_hash, v_draft, v_prep, p_country, p_region, now() + interval '7 days')
      on conflict on constraint report_deletion_tombstones_pkey do nothing;
    delete from public.report_draft_state s where s.owner_hash = p_owner_hash and s.draft_id = v_draft;
    delete from public.report_operation_claims c where c.owner_hash = p_owner_hash and c.draft_id = v_draft;
  end if;

  if v_report.location_kind is not null then
    insert into public.report_outbox (event_type, country, region, report_id, grid_id, district_id)
    values (case when v_report.location_kind = 'coarse_point' then 'hotspot_invalidate'
                 else 'district_total_invalidate' end,
            p_country, p_region, p_report_id, v_report.grid_id, v_report.district_id);
  end if;

  delete from public.report_idempotency_keys k
   where k.owner_hash = p_owner_hash and (k.target_id = p_report_id or k.result_id = p_report_id
         or (v_draft is not null and k.target_id = v_draft));
  delete from public.reports r where r.id = p_report_id;

  perform public.report_idem_store(p_owner_hash, p_country, p_region, 'delete', p_report_id,
            p_idempotency_key, p_payload_digest, 'none', null, 200::smallint);
  return jsonb_build_object('deleted', true, 'replayed', false);
end;
$$;

-- 8. Bounded cleanup sweep --------------------------------------------------------------------------------------------------
create or replace function public.purge_expired_report_data(p_batch integer default 1000)
returns jsonb language plpgsql security invoker set search_path = ''
as $$
declare n_prep integer; n_state integer; n_idem integer; n_claim integer; n_tomb integer; n_out integer;
begin
  delete from public.report_preparations where ctid in (
    select p.ctid from public.report_preparations p where p.expires_at < now() limit p_batch);
  get diagnostics n_prep = row_count;
  delete from public.report_draft_state where ctid in (
    select s.ctid from public.report_draft_state s where s.expires_at < now() limit p_batch);
  get diagnostics n_state = row_count;
  delete from public.report_idempotency_keys where ctid in (
    select k.ctid from public.report_idempotency_keys k where k.expires_at < now() limit p_batch);
  get diagnostics n_idem = row_count;
  delete from public.report_operation_claims where ctid in (
    select c.ctid from public.report_operation_claims c where c.expires_at < now() limit p_batch);
  get diagnostics n_claim = row_count;
  delete from public.report_deletion_tombstones where ctid in (
    select t.ctid from public.report_deletion_tombstones t where t.expires_at < now() limit p_batch);
  get diagnostics n_tomb = row_count;
  delete from public.report_outbox where ctid in (
    select o.ctid from public.report_outbox o
     where o.delivered_at is not null and o.delivered_at < now() - interval '7 days' limit p_batch);
  get diagnostics n_out = row_count;
  return jsonb_build_object('preparations', n_prep, 'draft_state', n_state, 'idempotency', n_idem,
                            'claims', n_claim, 'tombstones', n_tomb, 'outbox', n_out);
end;
$$;

-- Backend only ------------------------------------------------------------------------------------------------------------------
do $$
declare f record;
begin
  for f in
    select p.oid::regprocedure as sig
      from pg_proc p join pg_namespace n on n.oid = p.pronamespace
     where n.nspname = 'public' and p.proname = any (array[
       'report_location_shape_ok','report_addition_payload_ok','report_forbid_update','reports_guard_update',
       'report_idem_lookup','report_idem_store','accept_prepare_operation','publish_report_preparation',
       'create_report_from_preparation','update_report_consent','add_report_addition','withdraw_report',
       'delete_report','purge_expired_report_data'])
  loop
    execute format('revoke all on function %s from public, anon, authenticated', f.sig);
    execute format('grant execute on function %s to service_role', f.sig);
  end loop;
end $$;

commit;

notify pgrst, 'reload schema';