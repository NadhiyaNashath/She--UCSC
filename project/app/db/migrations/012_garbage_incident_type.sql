begin;

alter table public.report_analyses
  drop constraint report_analyses_incident_type_check;

alter table public.report_analyses
  add constraint report_analyses_incident_type_check
  check (incident_type in ('verbal_harassment','physical_harassment','stalking',
    'indecent_exposure','sexual_assault','assault','threat','theft','unsafe_environment',
    'other','unknown','garbage'));

commit;
