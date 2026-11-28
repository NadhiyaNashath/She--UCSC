-- Owner A: keep the whole case record of each journey's route graph beside its
-- advice, so a recorded journey can be replayed through any single agent for
-- testing (proposal 5.2). Aggregate tool output and agent sections only: no
-- coordinates, no account id. Purged with the advice row when it expires.
-- Safe to run whether or not 007 has already been applied.
alter table public.route_advice
  add column if not exists case_record jsonb not null default '{}'::jsonb
  check (jsonb_typeof(case_record) = 'object');
