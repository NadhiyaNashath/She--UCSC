# Legal information corpus

**Status:** retrieval code, migration 010, TODO-only templates, and an evaluation
runner are implemented. The corpus is empty. No legal provision, contact, authority
name, or expected source ID has been invented. Migration deployment, a qualified
legal reviewer, and a content owner are not verified or assigned.

## What this feature does

`lookup_legal_info` is an optional, default-off, read-only lookup in the incident
analysis tool framework. It maps only the constrained `incident_type`, `red_flags`,
and `subject` values into a fixed retrieval taxonomy. The stored report language is
injected by the job; the model cannot choose a language or supply a search string.
The lookup does not accept or search raw, redacted, or English report text. No report
text is sent to an embedding service or other retrieval provider; this implementation
uses local Postgres metadata tags and GIN indexes, not pgvector or external embeddings.

The deterministic relevance score is a tag-match score, not semantic similarity:
0.5 for an exact incident-type tag, 0.25 for any matching red-flag tag, and 0.25 for
an exact subject tag. Scores below 0.5 return `no_relevant_source_found`. Retrieval
requires exact language, active source metadata, a verification timestamp not in the
future, and a future re-verification date. No language translation or fallback is
performed.

The backend result for each found lookup includes the stored passage verbatim, a
provision citation, source title/citation/URL/language/version/verification date,
mapped taxonomy categories, and fixed general-information notices in Sinhala,
Tamil, and English. The model receives only source IDs, mapped categories, authority
types, and verified support-resource IDs; the legal text, citation URL, and notice
stay outside model context. Suggested authority types are pointers only. Any
attached support-resource IDs are resolved through the verified support-resource
lookup; names and contact details are not returned to the model. The analyst prompt
also prohibits legal claims in the incident summary. No legal passage or support
card is currently exposed through the report API.

## Corpus files and metadata

`data/legal/sources/` currently contains 2 real sources (DV Act en, Online Safety Act en inactive/pending), 5 pending sources (active=false), and synthetic DEMO rules (marked DEMO). Remove demo data with scripts/remove_demo_legal_data.sql.

- `source.template.json`: one metadata file per supplied source/version/language.
- `document.template.md`: exact source text, organized under `##` provision headings
  and optional `###` subheadings.

Copy these files for each source you supply. Metadata includes `source_id`, `title`,
`jurisdiction`, `citation`, `source_url`, `language`, `version`, `version_date`,
`retrieved_at`, `verified_by`, `verified_at`, `reverify_by`, `active`, and constrained
retrieval tags (`legal_categories`, `incident_types`, `red_flags`, `subjects`,
`authority_types`). Use a distinct stable source ID for each language/version.
Metadata and every chunk's citation snapshot are checked for consistency at lookup.
The importer rejects TODO markers, incomplete metadata, inactive/unverified records,
empty provisions, and paragraphs that exceed the chunk limit.

The checked-in Sri Lanka taxonomy is only a retrieval index. It does not assert that
an incident satisfies a legal definition, determine a legal outcome, or recommend a
specific action. A qualified reviewer must approve source tagging and authority
pointers for each entry.

## Adding, verifying, and updating a source

1. Obtain the exact text from a source owner or authoritative publication. Record
   the source URL and retrieval date. Do not copy model-generated text or summaries.
2. Ask a qualified legal professional to verify the text against the source, its
   title/citation, jurisdiction, language, version and effective date. Someone
   qualified must check every source text; a URL alone is not verification.
3. Use a separate source file for each language. Only ingest Sinhala or Tamil text
   that is itself an official text or has been independently reviewed as an exact
   translation. Never translate legal text with a model.
4. Record the verifier and timestamps in metadata. Set a re-verification date and
   have the qualified reviewer approve the taxonomy/authority tags. Keep `active`
   true only for a currently valid, reviewed version.
5. Organize text by provision headings and copy it exactly, preserving punctuation
   and wording. Run the importer from `project/`:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.import_legal_corpus `
     --metadata data\legal\sources\<source>.json `
     --document data\legal\sources\<source>.md
   ```

   The command emits SQL to stdout and never connects to a database. Have the
   authorized migration owner review and apply the SQL using an approved procedure.
   The API's service role is SELECT-only and cannot import or edit sources.
6. For a new source version, use a new source ID and metadata/document pair. An
   authorized migration owner must deactivate the superseded source after reviewing
   the replacement; source corrections and deactivation are not an application API.
7. Re-run retrieval tests and the evaluation after assigning expected source IDs.
   Confirm the stored passage matches the source and verify active/expiry behavior
   in the target database before enabling either tool flag.

The responsibility for maintaining the legal corpus is **unassigned**. The
qualified legal reviewer/content owner must be named before the legal flag is
enabled outside tests. The database migration owner is responsible for migration
review and controlled SQL application, not for providing legal approval.

## Evaluation and known gaps

`data/legal/eval/cases.template.json` has structured cases for all 11 incident types
in `en`, `si`, and `ta`, with no narrative query text. Expected source ID lists are
empty because no corpus or approved labels have been supplied. Therefore the
evaluator reports `not_measured` and a null hit rate; it must not be presented as a
retrieval score. Once a qualified reviewer labels expected IDs, run:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_legal_retrieval `
  --cases data\legal\eval\cases.template.json
```

The script uses the production lookup and prints only measurement counts/rate. It
contacts the configured Postgres/Supabase data source only when at least one case
has an expected source ID; it never calls Groq, an embedding service, or a legal site.

Open gaps: no source list or corpus content has been supplied; there are no expected
source IDs or measured retrieval results; legal category and authority mappings need
qualified review; the fixed Sinhala/Tamil notices need localization review; ownership
and re-verification cadence are unassigned; migration 010 deployment is unverified;
and `GET /reports/{report_id}/guidance` computes reporter guidance on request from
persisted `legal_source_ids` and `referral_resource_ids` (using active, verified
rows in the reporter's language plus the fixed legal notice). This feature is
general information, not legal
advice.

## Change note

- Added migration 010's service-role SELECT-only corpus tables and category indexes.
- Added enum-only retrieval, exact passage/citation results, support-resource ID
  pointers, default-off registration, and an `analysis-tools-v3` prompt.
- Added ingestion and evaluation templates without supplying any legal text or
  claiming an unmeasured hit rate.
