-- Applied manually in Supabase SQL Editor.

begin;
alter table public.report_cases drop constraint report_cases_reason_check;
alter table public.report_cases add constraint report_cases_reason_check
  check (reason in ('high_severity','red_flag','low_confidence','unknown_severity','analysis_failed','reviewer_disagreement'));
commit;