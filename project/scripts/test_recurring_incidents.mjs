// Isolated real PostgreSQL (WASM). Never connects to the configured Supabase.
// npm install --prefix .tmp-recurrence --no-save @electric-sql/pglite@0.6.1
// node project/scripts/test_recurring_incidents.mjs .tmp-recurrence/node_modules/@electric-sql/pglite/dist/index.js
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const { PGlite } = await import(process.argv[2] ? pathToFileURL(resolve(process.argv[2])).href : '@electric-sql/pglite');
const db = new PGlite();
let assertions = 0;
function check(value, message) { assert.ok(value, message); assertions++; }
async function scalar(sql, params = []) { return (await db.query(sql, params)).rows[0]?.value; }
async function rejects(sql, params, expected) {
  await assert.rejects(() => db.query(sql, params), (error) => error.message === expected); assertions++;
}
const officer = '00000000-0000-4000-8000-000000000001';
const outsider = '00000000-0000-4000-8000-000000000002';
const reportId = (number) => `10000000-0000-4000-8000-${String(number).padStart(12, '0')}`;
const key = (number) => `20000000-0000-4000-8000-${String(number).padStart(12, '0')}`;
try {
  // Minimal prerequisite schema; authority helper implementations are loaded
  // verbatim from migration 015 below. The feature migration is unmodified.
  await db.exec(`
    create role anon; create role authenticated; create role service_role bypassrls;
    create table public.reports(id uuid primary key,reference_code text,country text,region text,status text,
      location_kind text,grid_id text,incident_date date,time_period text,
      centroid_latitude double precision,centroid_longitude double precision);
    create table public.report_analyses(report_id uuid primary key references public.reports on delete cascade,
      state text,incident_type text,severity text,summary_en text,generation_token uuid default gen_random_uuid());
    create table public.report_integrity_checks(report_id uuid primary key references public.reports on delete cascade,
      state text,flags text[] default '{}');
    create table public.report_cases(id uuid primary key default gen_random_uuid(),
      report_id uuid references public.reports on delete cascade,state text,priority text default 'standard');
    create table public.officer_jurisdictions(officer_id uuid,country text,region text);
    insert into public.officer_jurisdictions values('${officer}','lk','western'),('${outsider}','lk','southern');
  `);
  const authority = await readFile(new URL('../app/db/migrations/015_authority_console.sql', import.meta.url), 'utf8');
  for (const name of ['authority_actions_append_only', 'authority_require_jurisdiction', 'authority_in_jurisdiction']) {
    const start = authority.indexOf(`create or replace function public.${name}(`);
    const end = authority.indexOf('$$;', start) + 3;
    await db.exec(authority.slice(start, end));
  }
  await db.exec(await readFile(new URL('../app/db/migrations/025_recurring_incidents.sql', import.meta.url), 'utf8'));
  async function add(number, daysAgo, period = 'night', type = 'verbal_harassment', grid = 'grid-A') {
    const id = reportId(number);
    await db.query(`insert into public.reports values($1,$2,'lk','western','received','coarse_point',$3,
      timezone('Asia/Colombo',now())::date-$4::integer,$5,6.9,79.8)`, [id, `SS-TEST${number}`, grid, daysAgo, period]);
    await db.query(`insert into public.report_analyses(report_id,state,incident_type,severity,summary_en)
      values($1,'completed',$2,'medium','A fictional processed summary.')`, [id, type]);
    await db.query(`insert into public.report_integrity_checks values($1,'completed','{}')`, [id]);
  }
  async function drain() {
    for (let i = 0; i < 30; i++) {
      const job = await scalar('select public.process_incident_pattern_job() value');
      if (job.failed) {
        const scope=(await db.query('select * from public.incident_pattern_jobs limit 1')).rows[0];
        await db.query('select public.refresh_incident_pattern_scope($1,$2,$3)',[scope.country,scope.region,scope.grid_id]);
      }
      assert.equal(job.failed ?? false, false, 'job must not silently fail');
      if (!job.processed) return;
    }
    throw Error('queue did not drain');
  }
  async function pattern(grid = 'grid-A', type = 'verbal_harassment') {
    return (await db.query('select * from public.incident_patterns where grid_id=$1 and incident_type=$2', [grid,type])).rows[0];
  }
  async function warnings() { return (await scalar("select public.public_incident_patterns('lk') value")).items; }
  async function action(p, name, n, report = null, target = null, actor = officer) {
    return scalar('select public.authority_act_incident_pattern($1,$2,$3,$4,$5,$6,$7,$8) value',
      [actor,p.id,name,'Fictional reviewer reason.',p.signature,key(n),report,target]);
  }

  await add(1, 6); await add(2, 3); await drain();
  check(!(await pattern()).qualifies, 'two incidents must not escalate');
  await add(3, 1); await drain();
  let p = await pattern();
  check(p.qualifies && p.event_count === 3 && p.date_count === 3, 'three dates create one grouped case');
  check(await scalar('select count(*)::int value from public.incident_pattern_cases') === 1, 'one case only');
  check((await warnings()).length === 0, 'unreviewed patterns are not public');
  await rejects('select public.authority_incident_pattern($1,$2)', [outsider,p.id], 'case_not_found');
  await action(p,'confirm',1);
  check((await warnings()).length === 1, 'confirmation publishes a qualifying warning');
  await action(p,'confirm',1);
  check(await scalar('select count(*)::int value from public.incident_pattern_actions') === 1, 'same key replays once');
  await rejects('select public.authority_act_incident_pattern($1,$2,$3,$4,$5,$6)',
    [officer,p.id,'dismiss','Different payload.',p.signature,key(1)],'idempotency_conflict');
  const published = (await warnings())[0];
  check(!JSON.stringify(published).includes('summary') && !('report_count' in published) && !('report_id' in published), 'public metadata allowlist');

  await add(4,1); // another witness, same broad period, same date
  check((await warnings()).length === 0,'pending queue suppresses a stale warning immediately');
  await drain(); p = await pattern();
  check(p.event_count === 3 && p.report_count === 4,'same event bucket does not inflate counts');
  check((await warnings()).length === 0,'new evidence requires fresh confirmation');
  await rejects('select public.authority_act_incident_pattern($1,$2,$3,$4,$5,$6)',
    [officer,p.id,'confirm','Reviewed.','00000000000000000000000000000000',key(2)],'pattern_changed');
  await action(p,'exclude_report',3,reportId(3)); p=await pattern();
  check(p.event_count === 3,'excluding one witness retains the other event');
  await action(p,'exclude_report',4,reportId(4)); p=await pattern();
  check(!p.qualifies,'excluding the remaining witness drops the threshold');
  await rejects('select public.authority_act_incident_pattern($1,$2,$3,$4,$5,$6)',
    [officer,p.id,'confirm','Reviewed.',p.signature,key(5)],'threshold_not_met');
  await action(p,'restore_report',6,reportId(3)); p=await pattern();
  await action(p,'confirm',7);
  await db.query("update public.reports set status='withdrawn' where id=$1",[reportId(1)]);
  check((await warnings()).length === 0,'withdrawal suppresses public warning before worker runs');
  await drain(); check(!(await pattern()).qualifies,'withdrawn report no longer counts');

  await add(5,4,'night','verbal_harassment','grid-B');
  await add(6,4,'night','verbal_harassment','grid-B');
  await add(7,4,'night','verbal_harassment','grid-B'); await drain();
  check(!(await pattern('grid-B')).qualifies,'three witnesses on one day do not prove recurrence');
  await add(8,3,'night','verbal_harassment','grid-B'); await drain();
  check(!(await pattern('grid-B')).qualifies,'two dates but only two events remain below threshold');
  await add(9,3,'morning','verbal_harassment','grid-B'); await drain();
  check((await pattern('grid-B')).qualifies,'three events across two dates qualify');
  let b=await pattern('grid-B');
  await action(b,'same_event',8,reportId(9),reportId(8)); b=await pattern('grid-B');
  check(!b.qualifies && b.event_count===2,'officer merge groups two candidate events');
  await action(b,'separate_event',9,reportId(9)); b=await pattern('grid-B');
  check(b.qualifies,'officer can split a proposed same-event group');
  await db.query("update public.report_integrity_checks set flags=array['possible_spam'] where report_id=$1",[reportId(9)]);
  await drain(); check(!(await pattern('grid-B')).qualifies,'pattern review never bypasses spam flags');

  await add(10,40); await drain();
  check(!(await pattern()).qualifies,'old incident submitted today does not count');
  await add(11,2,'night','theft'); await drain();
  check(!(await pattern('grid-A','theft')).qualifies,'incident categories are separated');
  await db.query('delete from public.reports where id=$1',[reportId(3)]); await drain();
  check(await scalar('select count(*)::int value from public.incident_pattern_reports where report_id=$1',[reportId(3)])===0,'report deletion cascades links and linked actions');

  await add(12,2,'morning','stalking','grid-C'); await add(13,2,'afternoon','stalking','grid-C');
  await add(14,1,'night','stalking','grid-C'); await drain();
  check((await pattern('grid-C','stalking')).qualifies,'known different periods provide separate candidate events');
  await add(15,2,'unknown','stalking','grid-C'); await drain();
  check(!(await pattern('grid-C','stalking')).qualifies,'unknown time collapses automatic buckets for the date');
  let c=await pattern('grid-C','stalking');
  await action(c,'same_event',14,reportId(12),reportId(15)); c=await pattern('grid-C','stalking');
  check(!c.qualifies && c.event_count===2,'same-event merge must never split an unknown-time bucket');
  await action(c,'separate_event',10,reportId(13)); c=await pattern('grid-C','stalking');
  check(c.qualifies,'manual event split remains effective with an unknown-time witness');
  await action(c,'confirm',11);
  await db.query("insert into public.report_cases(report_id,state,priority) values($1,'open','high')",[reportId(14)]);
  check((await warnings()).length===0,'individual pending review immediately invalidates warning');
  await drain(); check(!(await pattern('grid-C','stalking')).qualifies,'unresolved individual cases cannot be published via a pattern');
  check(await scalar('select priority value from public.report_cases where report_id=$1',[reportId(14)])==='high','individual urgent case remains unchanged');
  await db.query("update public.report_cases set state='confirmed' where report_id=$1",[reportId(14)]);
  await drain(); c=await pattern('grid-C','stalking'); await action(c,'confirm',12);
  check((await warnings()).length===1,'individual confirmation restores eligibility after pattern re-review');
  await db.exec("update public.incident_pattern_policy set version='recurrence-v2'");
  check((await warnings()).length===0,'policy change suppresses warnings immediately');
  await drain(); c=await pattern('grid-C','stalking'); await action(c,'confirm',13);
  await db.query("update public.incident_patterns set evaluated_on=evaluated_on-1 where id=$1",[c.id]);
  check((await warnings()).length===0,'yesterday evaluation cannot publish today');
  await db.exec('select public.sweep_incident_patterns()');
  check(await scalar('select count(*)::int value from public.incident_pattern_jobs')>0,'daily sweep queues quiet scopes');
  await drain();

  await add(16,1,'night','theft','grid-D'); await add(17,2,'night','theft','grid-D');
  await add(18,3,'night','theft','grid-D');
  await db.query("update public.report_integrity_checks set state='pending' where report_id=$1",[reportId(18)]);
  await drain(); check(!(await pattern('grid-D','theft')).qualifies,'unavailable integrity never counts as a passed check');
  await db.query("update public.reports set incident_date=null where id=$1",[reportId(18)]);
  await db.query("update public.report_integrity_checks set state='completed' where report_id=$1",[reportId(18)]);
  await drain(); check(!(await pattern('grid-D','theft')).qualifies,'missing incident dates do not use submission dates');
  await db.query("update public.report_analyses set incident_type='assault' where report_id=$1",[reportId(17)]);
  await drain(); check((await pattern('grid-D','theft')).report_count===1,'reclassification removes previous type membership from counts');

  const listing = await scalar('select public.authority_incident_patterns($1,1) value',[officer]);
  check(listing.items.length===1,'queue uses bounded pages');
  const after=listing.items[0];
  const next=await scalar('select public.authority_incident_patterns($1,100,$2,$3) value',[officer,after.updated_at,after.id]);
  check(next.items.every(row=>row.id!==after.id),'keyset page excludes its cursor row');
  const timeline=await scalar('select public.authority_incident_pattern($1,$2,1) value',[officer,c.id]);
  check(timeline.reports.length===1,'timeline is bounded independently of aggregate counting');
  const last=timeline.reports[0];
  const nextReports=await scalar('select public.authority_incident_pattern($1,$2,100,$3,$4) value',
    [officer,c.id,last.incident_date ?? '0001-01-01',last.report_id]);
  check(nextReports.reports.every(row=>row.report_id!==last.report_id),'timeline keyset excludes the preceding report');

  await db.exec(`create function public.synthetic_recurrence_failure() returns trigger language plpgsql as
    $$ begin raise exception 'synthetic_failure'; end; $$;
    create trigger synthetic_failure before update on public.incident_patterns
    for each row execute function public.synthetic_recurrence_failure();
    select public.enqueue_incident_pattern('lk','western','grid-C');
    select public.enqueue_incident_pattern('lk','western','grid-C');`);
  check(await scalar('select count(*)::int value from public.incident_pattern_jobs')===1,'scope enqueue is idempotent');
  const beforeFailure=await scalar('select updated_at::text value from public.incident_patterns where id=$1',[c.id]);
  for(let attempt=1;attempt<=5;attempt++) {
    await db.exec('update public.incident_pattern_jobs set available_at=now()');
    const failed=await scalar('select public.process_incident_pattern_job() value');
    check(failed.processed && failed.failed,`failed job attempt ${attempt} is visible`);
  }
  check(await scalar('select failed value from public.incident_pattern_jobs')===true,'five failures stop automatic retries');
  check(await scalar('select updated_at::text value from public.incident_patterns where id=$1',[c.id])===beforeFailure,'failed refresh rolls back partial changes');
  check(!(await scalar('select public.process_incident_pattern_job() value')).processed,'failed jobs are not hot-looped');
  await db.exec(`drop trigger synthetic_failure on public.incident_patterns;
    drop function public.synthetic_recurrence_failure();`);
  await db.query("update public.report_analyses set state='completed' where report_id=$1",[reportId(14)]);
  check(await scalar('select attempts value from public.incident_pattern_jobs')===0,'new source changes reset failed scope work');
  await drain();

  await db.exec('set role authenticated');
  await assert.rejects(()=>db.query('select * from public.incident_patterns'));
  await assert.rejects(()=>db.query("select public.public_incident_patterns('lk')")); assertions+=2;
  await db.exec('reset role');
  console.log(`Recurring incidents: ${assertions} PostgreSQL assertions passed.`);
} catch(error) {
  console.error(`Recurring incident test failed: ${error.message}`);
  process.exitCode=1;
} finally { await db.close(); }
