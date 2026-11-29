delete from public.legal_source_chunks where source_id in (select source_id from public.legal_sources where title ilike '%DEMO%');
delete from public.legal_sources where title ilike '%DEMO%';
