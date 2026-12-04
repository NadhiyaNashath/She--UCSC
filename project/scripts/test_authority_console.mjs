// Runs migrations 004, 005, 006, 007 (case reasons) and 015 in a disposable in-memory PostgreSQL instance;
// never connects to Supabase. Cases are opened the way the analysis worker opens them (006 functions).
// Install @electric-sql/pglite separately, or point PGLITE_MODULE at its dist/index.js. All data is fictional.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

const { PGlite } = await import(process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href : '@electric-sql/pglite');
const db = new PGlite();
const officer = '00000000-0000-4000-8000-0000000000a1';
const outsider = '00000000-0000-4000-8000-0000000000a2';
const reporter = '00000000-0000-4000-8000-0000000000b1';
const digest = 'a'.repeat(64);
const MIGRATIONS = ['004_reporting_tables.sql', '005_reporting_functions.sql', '006_incident_analysis.sql',
  '007_case_reason_reviewer_disagreement.sql', '015_authority_console.sql'];
let checks = 0;
const check = (value, message) => { assert.ok(value, message); checks++; };
// Decimals from the database are compared with a tolerance, never with ===.
const near = (actual, expected) => Math.abs(Number(actual) - expected) < 1e-9;
const byText = (a, b) => a.localeCompare(b);
async function rejects(query, params, expected) {
  await assert.rejects(db.query(query, params), (error) =>
    (expected.length === 5 && /^[0-9A-Z]{5}$/.test(expected) ? error.code === expected : error.message === expected));
  checks++;
}
const as = (role) => db.exec(`reset role; set role ${role}`);
const owner = () => db.exec('reset role');

let reportNumber = 0;
async function report({ region = 'western', location = 'cell', daysAgo = 1 } = {}) {
  reportNumber++;
  const point = location === 'cell';
  const { rows: [{ id }] } = await db.query(`
    insert into public.reports (reference_code, country, region, received_at, source_revision, input_method, subject,
      redacted_source_text, english_text, language, language_source, translation_status, time_period,
      location_kind, district_id, grid_id, centroid_latitude, centroid_longitude, resolution_m)
    values ($1, 'lk', $2, now() - ($3 || ' days')::interval, 1, 'text', 'me', 'Fictional redacted text.',
      'Fictional redacted text.', 'en', 'detected', 'not_required', 'evening', $4, $5, $6, $7, $8, $9) returning id`,
  [`SS-TEST${String(reportNumber).padStart(4, '0')}`, region, String(daysAgo), point ? 'coarse_point' : 'district',
    point ? null : 'colombo', point ? 'G-1' : null, point ? 6.93 : null, point ? 79.85 : null, point ? 1000 : null]);
  return id;
}
// The worker's path: claim the analysis, then complete it (escalating or not) or fail it.
async function analyse(reportId, region, { escalate = true, fail = false, reason = 'high_severity' } = {}) {
  const { rows: [{ r: claim }] } = await db.query(
    `select public.start_report_analysis($1, 'lk', $2) as r`, [reportId, region]);
  if (fail) {
    await db.query(`select public.fail_report_analysis($1, 'lk', $2, $3)`, [reportId, region, claim.generation_token]);
  } else {
    await db.query(`select public.complete_report_analysis($1, 'lk', $2, $3, 'stalking', 'high', 0.82,
        array['in_danger_now'], array['offender_description'], 'Fictional AI summary.', 'v-test', 'model-test',
        $4, $5, $6)`,
    [reportId, region, claim.generation_token, escalate, escalate ? 'high' : null, escalate ? reason : null]);
  }
  return (await db.query('select id from public.report_cases where report_id = $1', [reportId])).rows[0]?.id;
}
const act = (caseId, decision, key, payload = digest) => db.query(
  `select public.authority_record_action($1, 'officer@example.invalid', $2, $3, 'Fictional reason.', $4, $5) as r`,
  [officer, caseId, decision, key, payload]);
const list = async (who = officer) => (await db.query(
  'select * from public.authority_list_cases($1, 50)', [who])).rows;
const log = async () => (await db.query('select * from public.authority_list_actions($1, 50)', [officer])).rows;
const scope = async () => (await db.query('select public.authority_map_scope($1) as r', [officer])).rows[0].r;

try {
  await db.exec(`
    create role anon; create role authenticated;
    -- As in Supabase, the backend role bypasses row-level security; table grants still apply.
    create role service_role bypassrls;
    create schema auth;
    create table auth.users (id uuid primary key, email text);
    insert into auth.users values ('${officer}', 'officer@example.invalid'), ('${outsider}', 'other@example.invalid'),
                                  ('${reporter}', 'reporter@example.invalid');
  `);
  for (const file of MIGRATIONS) {
    await db.exec(await readFile(new URL(`../app/db/migrations/${file}`, import.meta.url), 'utf8'));
  }
  await db.query(`insert into public.officer_jurisdictions (officer_id, country, region) values ($1, 'lk', 'western')`, [officer]);

  // Cases come from the analysis worker's own functions: escalated, not escalated, failed, out of jurisdiction.
  const western = await report();
  const quiet = await report();
  const failed = await report();
  const southern = await report({ region: 'southern' });
  await as('service_role');
  const caseId = await analyse(western, 'western');
  check(caseId, 'an escalated analysis opens a report case');
  check(!(await analyse(quiet, 'western', { escalate: false })), 'a report that is not escalated has no case');
  const failedCase = await analyse(failed, 'western', { fail: true });
  const far = await analyse(southern, 'southern');

  await rejects('select * from public.authority_list_cases($1, 50)', [outsider], 'no_jurisdiction');
  const rows = await list();
  check(rows.map((row) => row.id).sort(byText).join() === [caseId, failedCase].sort(byText).join(),
    'only cases in jurisdiction are listed');
  const row = rows.find((r) => r.id === caseId);
  check(row.state === 'open' && row.priority === 'high' && row.reason === 'high_severity', 'case fields come from report_cases');
  check(row.incident_type === 'stalking' && row.summary_en === 'Fictional AI summary.'
    && row.red_flags.join() === 'in_danger_now' && near(row.confidence, 0.82), 'analysis fields come from report_analyses');
  check(row.reference_code === 'SS-TEST0001' && row.grid_id === 'G-1', 'reference code and coarse cell are shown');
  check(near(row.cell_latitude, 6.93) && near(row.cell_longitude, 79.85), 'a coarse case carries its grid cell centre');
  check(!('redacted_source_text' in row) && !('english_text' in row) && !('centroid_latitude' in row), 'no report text or position');
  const failedRow = rows.find((r) => r.id === failedCase);
  check(failedRow.reason === 'analysis_failed' && failedRow.analysis_state === 'failed' && failedRow.summary_en === null,
    'a failed analysis still reaches an officer, without a summary');
  check(rows.every((r) => r.in_jurisdiction === true), 'own-area cases are marked as in jurisdiction');

  // Whole country, read-only: other regions are listed and readable, never decidable, and never show identity.
  const everywhere = (await db.query('select * from public.authority_list_cases($1, 50, null, null, true)', [officer])).rows;
  check(everywhere.some((r) => r.id === far && r.in_jurisdiction === false) && everywhere.length === 3,
    'the whole-country view adds other regions, marked as outside the officer area');
  const [farRow] = (await db.query('select * from public.authority_get_case($1, $2)', [officer, far])).rows;
  check(farRow && farRow.in_jurisdiction === false, 'a case in another region can be read');
  await rejects('select * from public.authority_list_cases($1, 50, null, null, true)', [outsider], 'no_jurisdiction');
  await rejects(`select public.authority_record_action($1, 'o@example.invalid', $2, 'confirm', 'x', $3, $4)`,
    [officer, far, '00000000-0000-4000-8000-000000000c09', digest], 'outside_jurisdiction');
  check((await db.query('select state from public.report_cases where id = $1', [far])).rows[0].state === 'open',
    'a refused decision changes nothing');
  await owner();
  const { rows: [farConsent] } = await db.query(`insert into public.report_consents
    (report_id, country, region, decision_number, choice, consent_notice_version, notice_locale, provenance)
    values ($1, 'lk', 'southern', 1, 'share_identity', 'v1', 'en', 'create') returning id`, [southern]);
  await db.query(`insert into public.reporter_identities (report_id, user_id, consent_id, country, region)
    values ($1, $2, $3, 'lk', 'southern')`, [southern, reporter, farConsent.id]);
  await as('service_role');
  check((await db.query('select * from public.authority_get_case($1, $2)', [officer, far])).rows[0]
    .identity_user_id === null, 'reporter identity is never given outside the officer area, even with consent');
  check((await db.query('select * from public.authority_get_case($1, $2)', [officer, caseId])).rows[0]
    .identity_user_id === null, 'no identity without consent');
  await owner();
  const { rows: [consent] } = await db.query(`insert into public.report_consents
    (report_id, country, region, decision_number, choice, consent_notice_version, notice_locale, provenance)
    values ($1, 'lk', 'western', 1, 'share_identity', 'v1', 'en', 'create') returning id`, [western]);
  await db.query(`insert into public.reporter_identities (report_id, user_id, consent_id, country, region)
    values ($1, $2, $3, 'lk', 'western')`, [western, reporter, consent.id]);
  await as('service_role');
  check((await db.query('select * from public.authority_get_case($1, $2)', [officer, caseId])).rows[0]
    .identity_user_id === reporter, 'identity is resolvable only while consent is current');

  // Recording actions moves report_cases.state.
  const k1 = '00000000-0000-4000-8000-000000000c01';
  const k2 = '00000000-0000-4000-8000-000000000c02';
  const first = (await act(caseId, 'request_info', k1)).rows[0].r;
  check(first.case_state === 'info_requested' && first.replayed === false && first.reference_code === 'SS-TEST0001',
    'a request for information is recorded');
  check(!('officer_id' in first) && !('idempotency_key' in first) && !('state_after' in first), 'internal fields are not returned');
  check((await db.query('select state from public.report_cases where id = $1', [caseId])).rows[0].state === 'info_requested',
    'the case state moves');
  check((await act(caseId, 'request_info', k1)).rows[0].r.replayed === true, 'a repeated request replays');
  check((await log()).length === 1, 'a replay adds no entry');
  await rejects(`select public.authority_record_action($1, 'o@example.invalid', $2, 'confirm', 'x', $3, $4)`,
    [officer, caseId, k1, 'b'.repeat(64)], 'idempotency_conflict');
  await rejects(`select public.authority_record_action($1, 'o@example.invalid', $2, 'confirm', 'x', $3, $4)`,
    [officer, '00000000-0000-4000-8000-00000000dead', k2, digest], 'case_not_found');
  await rejects(`select public.authority_record_action($1, 'o@example.invalid', $2, 'escalate', 'x', $3, $4)`,
    [officer, caseId, k2, digest], 'invalid_input');
  check((await act(caseId, 'confirm', k2)).rows[0].r.case_state === 'confirmed', 'confirm closes the case');
  await rejects(`select public.authority_record_action($1, 'o@example.invalid', $2, 'dismiss', 'x', $3, $4)`,
    [officer, caseId, '00000000-0000-4000-8000-000000000c03', digest], 'case_closed');
  const entries = await log();
  check(entries.length === 2 && entries[0].decision === 'confirm' && entries[0].reference_code === 'SS-TEST0001',
    'the log is newest first');
  const paged = (await db.query('select * from public.authority_list_actions($1, 1, $2, $3)',
    [officer, entries[0].recorded_at, entries[0].id])).rows;
  check(paged.length === 1 && paged[0].id === entries[1].id, 'keyset paging continues after the cursor');
  await rejects('select * from public.authority_list_cases($1, 102)', [officer], 'invalid_input');

  // The log cannot be changed.
  await rejects('update public.authority_actions set reason = $1', ['changed'], '42501');
  await rejects('delete from public.authority_actions', [], '42501');
  await rejects('truncate public.authority_actions', [], '42501');
  await rejects('insert into public.officer_jurisdictions values ($1, $2, $3)', [officer, 'lk', 'southern'], '42501');
  await owner();
  await rejects('update public.authority_actions set reason = $1', ['changed'], 'authority_action_append_only');
  await rejects('delete from public.authority_actions', [], 'authority_action_append_only');

  // Clients have no access at all.
  for (const role of ['anon', 'authenticated']) {
    await as(role);
    await rejects('select * from public.authority_actions', [], '42501');
    await rejects('select * from public.officer_jurisdictions', [], '42501');
    await rejects('select * from public.authority_list_cases($1, 50)', [officer], '42501');
    await rejects('select public.authority_map_scope($1)', [officer], '42501');
  }

  // Map scope: the officer's jurisdictions, and district totals of three or more recent district-only reports.
  await owner();
  for (let i = 0; i < 3; i++) await report({ location: 'district' });
  await report({ location: 'district', daysAgo: 40 });
  for (let i = 0; i < 4; i++) await report({ region: 'southern', location: 'district' });
  await as('service_role');
  let map = await scope();
  check(JSON.stringify(map.jurisdictions) === '[{"region":"western","country":"lk"}]', 'jurisdictions for the map');
  check(map.district_totals.length === 1 && map.district_totals[0].report_count === 3
    && map.district_totals[0].region === 'western', 'district totals in jurisdiction, last 30 days, three or more');
  check(JSON.stringify(map.countries) === '["lk"]', 'the countries the officer works in');
  const wide = (await db.query('select public.authority_map_scope($1, true) as r', [officer])).rows[0].r;
  check(wide.district_totals.map((d) => `${d.region}:${d.report_count}`).sort().join() === 'southern:4,western:3',
    'the whole-country view adds other regions\' district totals');
  await owner();
  const lastDistrict = (await db.query(`select id from public.reports where location_kind = 'district' and region = 'western'
    and received_at > now() - interval '30 days' limit 1`)).rows[0].id;
  await db.query(`update public.reports set status = 'withdrawn', withdrawn_at = now() where id = $1`, [lastDistrict]);
  await as('service_role');
  map = await scope();
  check(map.district_totals.length === 0, 'a withdrawal drops a district total below three at once');

  // Withdrawal hides the case and its log entries at once.
  await owner();
  await db.query(`update public.reports set status = 'withdrawn', withdrawn_at = now() where id = $1`, [western]);
  await as('service_role');
  check(!(await list()).some((r) => r.id === caseId), 'a withdrawn report has no case in the queue');
  check((await log()).length === 0, 'its log entries are no longer shown');
  await rejects(`select public.authority_record_action($1, 'o@example.invalid', $2, 'confirm', 'x', $3, $4)`,
    [officer, caseId, '00000000-0000-4000-8000-000000000c04', digest], 'case_not_found');

  // Deleting a report as the backend deletes its case and log entries through the cascade.
  await db.query('delete from public.reports where id = $1', [western]);
  await owner();
  check((await db.query('select count(*)::int as n from public.report_cases where id = $1', [caseId])).rows[0].n === 0,
    'deleting the report deletes its case');
  check((await db.query('select count(*)::int as n from public.authority_actions')).rows[0].n === 0,
    'and its action log entries');
  console.log(`authority console migration: ${checks} checks passed`);
} finally {
  await db.close();
}
