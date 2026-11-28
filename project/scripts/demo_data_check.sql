-- DEMO DATA ONLY. Read-only counts and lookup coverage checks.
-- Garbage is excluded by design. Unknown coverage represents confidence >= 0.5.

select 'support_resources'::text as table_name,
       count(*) as total_rows,
       count(*) filter (
           where active and verified_at <= now() and reverify_by > now()
       ) as active_current_rows,
       count(*) filter (
           where upper(name_en) like '%DEMO%'
              or upper(verified_by) like '%DEMO%'
       ) as demo_marked_rows
from public.support_resources
union all
select 'legal_sources',
       count(*),
       count(*) filter (
           where active and verified_at <= now() and reverify_by > now()
       ),
       count(*) filter (
           where upper(title) like '%DEMO%'
              or upper(citation) like '%DEMO%'
              or upper(verified_by) like '%DEMO%'
       )
from public.legal_sources
union all
select 'legal_source_chunks',
       count(*),
       count(*) filter (
           where exists (
               select 1
               from public.legal_sources source
               where source.source_id = legal_source_chunks.source_id
                 and source.active
                 and source.verified_at <= now()
                 and source.reverify_by > now()
           )
       ),
       count(*) filter (
           where upper(source_title) like '%DEMO%'
              or upper(source_citation) like '%DEMO%'
       )
from public.legal_source_chunks
order by table_name;

with incident_mapping(incident_type, support_categories, legal_tags) as (
    values
        ('verbal_harassment', array['helpline', 'women_bureau']::text[],
            array['harassment', 'reporting_procedure']::text[]),
        ('physical_harassment', array['helpline', 'police', 'medical', 'women_bureau']::text[],
            array['harassment', 'physical_violence', 'reporting_procedure']::text[]),
        ('stalking', array['helpline', 'police', 'shelter', 'women_bureau']::text[],
            array['harassment', 'personal_safety', 'reporting_procedure']::text[]),
        ('indecent_exposure', array['helpline', 'women_bureau']::text[],
            array['harassment', 'sexual_violence', 'reporting_procedure']::text[]),
        ('sexual_assault', array['helpline', 'police', 'medical', 'women_bureau']::text[],
            array['sexual_violence', 'physical_violence', 'reporting_procedure']::text[]),
        ('assault', array['helpline', 'police', 'medical']::text[],
            array['physical_violence', 'reporting_procedure']::text[]),
        ('threat', array['helpline', 'police', 'shelter']::text[],
            array['threats', 'personal_safety', 'reporting_procedure']::text[]),
        ('theft', array['police', 'legal_aid', 'helpline']::text[],
            array['property', 'reporting_procedure']::text[]),
        ('unsafe_environment', array['helpline', 'police', 'shelter']::text[],
            array['personal_safety', 'reporting_procedure']::text[]),
        ('other', array['helpline', 'women_bureau']::text[],
            array['reporting_procedure']::text[]),
        ('unknown', array['helpline', 'women_bureau']::text[],
            array['reporting_procedure']::text[])
),
languages(language) as (
    values ('en'::text), ('si'::text), ('ta'::text)
),
country_districts(districts) as (
    values (
        array[
            'ampara', 'anuradhapura', 'badulla', 'batticaloa', 'colombo',
            'galle', 'gampaha', 'hambantota', 'jaffna', 'kalutara', 'kandy',
            'kegalle', 'kilinochchi', 'kurunegala', 'mannar', 'matale',
            'matara', 'monaragala', 'mullaitivu', 'nuwara_eliya',
            'polonnaruwa', 'puttalam', 'ratnapura', 'trincomalee', 'vavuniya'
        ]::text[]
    )
)
select mapping.incident_type,
       language.language,
       mapping.support_categories,
       mapping.legal_tags,
       exists (
           select 1
           from public.support_resources resource
           cross join country_districts
           where resource.country = 'lk'
             and resource.category = any(mapping.support_categories)
             and resource.active
             and resource.verified_at <= now()
             and resource.reverify_by > now()
             and resource.districts_served @> country_districts.districts
             and resource.districts_served <@ country_districts.districts
             and (
                 language.language = any(resource.languages_supported)
                 or 'en' = any(resource.languages_supported)
             )
       ) as has_support_card,
       exists (
           select 1
           from public.legal_source_chunks chunk
           join public.legal_sources source on source.source_id = chunk.source_id
           where source.jurisdiction = 'LK'
             and source.language = language.language
             and source.active
             and source.verified_at <= now()
             and source.reverify_by > now()
             and mapping.incident_type = any(source.incident_types)
             and source.subjects @> array['me']::text[]
             and source.legal_categories && mapping.legal_tags
             and chunk.language = source.language
             and chunk.source_title = source.title
             and chunk.source_citation = source.citation
             and chunk.source_url = source.source_url
             and chunk.source_version = source.version
             and chunk.source_version_date = source.version_date
             and chunk.source_verified_at = source.verified_at
             and chunk.legal_categories = source.legal_categories
             and chunk.incident_types = source.incident_types
             and chunk.red_flags = source.red_flags
             and chunk.subjects = source.subjects
       ) as has_legal_passage
from incident_mapping mapping
cross join languages language
order by mapping.incident_type, language.language;
