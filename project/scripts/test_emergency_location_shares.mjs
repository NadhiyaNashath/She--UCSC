// Runs only in a disposable in-memory PostgreSQL instance; never connects to Supabase.
// Install @electric-sql/pglite separately, or point PGLITE_MODULE at its dist/index.js.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';

const { PGlite } = await import(process.env.PGLITE_MODULE
  ? pathToFileURL(process.env.PGLITE_MODULE).href : '@electric-sql/pglite');
const db = new PGlite();
const owner = '11111111-1111-4111-8111-111111111111';
const other = '22222222-2222-4222-8222-222222222222';
const token = 'A'.repeat(43);
const nextToken = 'B'.repeat(43);
let checks = 0;
function check(value, message) { assert.ok(value, message); checks++; }
async function denied(query, params = [], code = '42501') {
  await assert.rejects(db.query(query, params), (error) => error.code === code);
  checks++;
}
async function as(role, user = '') {
  await db.exec(`reset role; set role ${role}`);
  await db.query("select set_config('request.jwt.claim.sub', $1, false)", [user]);
}
async function start(id = token, latitude = 6.9) {
  return (await db.query('select * from public.start_emergency_location_share($1,$2,$3,$4)',
    [id, latitude, 79.8, 12])).rows;
}
try {
  await db.exec(`
    create role anon; create role authenticated;
    create schema auth;
    create table auth.users (id uuid primary key);
    create function auth.uid() returns uuid language sql stable as
      $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
    grant usage on schema auth to anon, authenticated;
    insert into auth.users values ('${owner}'), ('${other}');
  `);
  await db.exec(await readFile(new URL('../app/db/migrations/007_emergency_location_shares.sql', import.meta.url), 'utf8'));
  await as('authenticated', owner);
  const [created] = await start();
  check(created.share_id === token && created.user_id === owner, 'owner and token are bound by the database');
  check(new Date(created.expires_at) - new Date(created.updated_at) === 1800000, 'deadline is 30 minutes');
  const [reused] = await start(nextToken, 7.1);
  check(reused.share_id === token, 'repeated starts reuse the active link');
  check(new Date(reused.expires_at).getTime() === new Date(created.expires_at).getTime(), 'deadline never extends');
  check(reused.latitude === 7.1, 'start replaces the last fix');
  await denied("update public.emergency_location_shares set expires_at = now() + interval '1 day'");
  await denied('delete from public.emergency_location_shares');
  await denied('insert into public.emergency_location_shares (user_id) values ($1)', [owner]);
  await as('anon');
  const [publicView] = (await db.query('select * from public.read_emergency_location_share($1)', [token])).rows;
  check(publicView.latitude === 7.1 && !('user_id' in publicView) && !('country' in publicView), 'public view excludes identity');
  await denied('select * from public.emergency_location_shares');
  await denied('select * from public.start_emergency_location_share($1,1,1,1)', [nextToken]);
  await denied('select * from public.update_emergency_location_share($1,1,1,1)', [token]);
  await denied('select * from public.end_emergency_location_share($1)', [token]);
  await as('authenticated', other);
  check((await db.query('select * from public.emergency_location_shares')).rows.length === 0, 'RLS hides other owners');
  check((await db.query('select * from public.update_emergency_location_share($1,1,1,1)', [token])).rows.length === 0, 'other user cannot update');
  check((await db.query('select * from public.end_emergency_location_share($1)', [token])).rows.length === 0, 'other user cannot revoke');
  await as('authenticated', owner);
  const [updated] = (await db.query('select * from public.update_emergency_location_share($1,8,80,20)', [token])).rows;
  check(updated.latitude === 8 && updated.accuracy_m === 20, 'owner replaces the fix');
  check(new Date(updated.expires_at).getTime() === new Date(created.expires_at).getTime(), 'updates preserve expiry');
  await denied('select * from public.update_emergency_location_share($1,91,80,20)', [token], '23514');
  await denied('select * from public.update_emergency_location_share($1,8,80,-1)', [token], '23514');
  await db.exec("reset role; update public.emergency_location_shares set updated_at = now() - interval '2 minutes', expires_at = now() - interval '1 second'");
  await as('anon');
  check((await db.query('select * from public.read_emergency_location_share($1)', [token])).rows.length === 0, 'expired links are unreadable');
  await as('authenticated', owner);
  check((await db.query('select * from public.update_emergency_location_share($1,8,80,20)', [token])).rows.length === 0, 'updates cannot revive expiry');
  const [replacement] = await start(nextToken);
  check(replacement.share_id === nextToken, 'new start replaces an expired link');
  check((await db.query('select * from public.end_emergency_location_share($1)', [nextToken])).rows.length === 1, 'owner revokes');
  await as('anon');
  check((await db.query('select * from public.read_emergency_location_share($1)', [nextToken])).rows.length === 0, 'revocation immediately removes public access');
  await db.exec(`reset role;
    insert into auth.users select gen_random_uuid() from generate_series(1,1000);
    insert into public.emergency_location_shares
      (user_id,share_id,latitude,longitude,accuracy_m,updated_at,expires_at)
      select id, lpad(row_number() over ()::text,43,'x'), 1, 1, 1, now(), now() + interval '30 minutes'
      from auth.users where id not in ('${owner}','${other}');`);
  await as('authenticated', owner);
  await assert.rejects(start(), (error) => error.code === 'PT503'); checks++;
  await db.exec("reset role; update public.emergency_location_shares set updated_at = now() - interval '2 minutes', expires_at = now() - interval '1 second'");
  await as('authenticated', owner);
  await start();
  await db.exec('reset role');
  check(Number((await db.query('select count(*) as n from public.emergency_location_shares')).rows[0].n) === 1, 'expired entries are purged on start');
  await db.query('delete from auth.users where id = $1', [owner]);
  check(Number((await db.query('select count(*) as n from public.emergency_location_shares')).rows[0].n) === 0, 'account deletion cascades');
  console.log(`${checks} location-sharing PostgreSQL checks passed`);
} finally { await db.close(); }
