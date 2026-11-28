-- Post-import verification
select 'legal_sources' as table_name, language, count(*) as n
from public.legal_sources
where active = true and verified_by is not null and verified_at is not null
group by language;

select 'legal_chunks' as table_name, language, count(*) as n
from public.legal_source_chunks
group by language;

select 'support_resources' as table_name, category, count(*) as n
from public.support_resources
where active = true and verified_by is not null and verified_at is not null
group by category;

-- emergency health check (expect not_configured until rows inserted)
select * from public.support_resources_health_check();
