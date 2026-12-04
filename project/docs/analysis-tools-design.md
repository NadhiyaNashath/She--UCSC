# Incident analysis tools: design and implementation status

**Status: the severity-agent pipeline, generic framework,
`lookup_support_resources`, and `lookup_legal_info` are implemented.** The
strict application-controlled framework, opt-in lookup wiring, fail-safe lookup
fallback, unlinkable audit table, and both lookup tools are covered by mocked
tests. Lookup tools and the master flag default off. Similar-case
lookup is being built separately by a teammate and is not part of this change.
Migrations 008–012 are checked in; deployment application, audit retention, support
curator ownership, and qualified legal-review ownership are unverified/open. The
configured demo database returned two active support rows and one demo-marked
English legal source; support rows have no explicit demo metadata, and production
curation is unverified. See [routing-analysis-interface.md](routing-analysis-interface.md)
for the downstream routing interface.

## 1. Current implementation boundary

The live post-submission path is `IncidentAnalysisJob` in
`app/agents/incident_analysis/job.py`. The classifier supplies incident type and
red flags; the separate Severity Assessor in
`app/agents/incident_analysis/severity_assessor.py` owns severity. It sees only
the redacted source report text plus the classifier's incident type and red flags,
fills seven evidence factors before choosing severity, and returns a validated
structured assessment. When confidence is below the configured threshold, the
assessor runs parallel additional samples; the Severity Critic reviews all
assessments, and one challenged assessment may be revised once. The critic/reviser
also receive only the redacted report text. The job then applies the pure
`escalation_decision` rule and persists the final assessment. Escalation uses only
the final agent severity and existing serious red flags; it does not rewrite
severity. A failure is recorded for human review. The report ID, country, and
region are job/repository references, not model inputs. `agent.py` is a
fixed-output reference agent used only by the agent-contract tests; the live worker
is code-orchestrated, not a LangGraph graph.

The generic framework is in `app/agents/incident_analysis/tool_framework.py`, the
Groq JSON-protocol analyst adapter is in `app/modules/reports/provider_tools.py`,
and `app/agents/incident_analysis/tool_audit.py` writes migration-008 audit rows.
`build_analysis_tool_registry()` registers `lookup_support_resources` and
`lookup_legal_info`; the job constructs the optional loop only when a registered
tool and its master/per-tool flags are enabled. All lookup flags default off, so
the normal path runs the classifier and severity-agent pipeline without lookup
tools. If enabled, tool-assisted output may contribute red flags and references,
but never severity. The Severity Assessor owns severity; the critic challenges its
reasoning, and the reviser may change severity once.

After review/revision, one gate on the final analysis controls both the optional
model tool loop and deterministic lookups: garbage and unknown below 0.5
confidence skip both. `app/agents/incident_analysis/resource_lookup_mapping.json`
maps incident type, final severity, red flags, and report-language aliases to
support categories and legal tags. High severity and life-threat red flags order
helpline, police, and medical resources first. Guidance returns stored verified
IDs on request, caps output with `REPORT_GUIDANCE_RESOURCE_LIMIT` (default 5)
and `REPORT_GUIDANCE_LEGAL_PASSAGE_LIMIT` (default 3), and distinguishes
`lookup_failed` from an empty match (`unavailable`).

The no-tool job retains its current per-call timeouts. The opt-in tool path has a
single configured overall deadline capped at 90 seconds, hard-capped at three tool
steps, 8-second model-call limits, and at most two seconds per tool. The configured
Groq model defaults to `openai/gpt-oss-20b`; classifier, Severity Assessor,
Severity Critic, reviser, and tool-protocol outputs use strict Pydantic validation.
The classifier schema is
`IncidentAnalysisOutput` in `app/agents/incident_analysis/schemas.py`; its red-flag
enum includes `repeated_offender`, which does not establish offender identity.
Severity self-consistency is configured by `REPORT_SEVERITY_SELF_CONSISTENCY_THRESHOLD`
(default `0.65`), `REPORT_SEVERITY_SELF_CONSISTENCY_RUNS` (default `3`, maximum `5`),
and `REPORT_SEVERITY_ASSESSOR_TIMEOUT_SECONDS` (default `20`). The job emits fixed
stage reason codes and factor values to structured logs; factor evidence notes and
report text are not logged or persisted in the analysis schema.

Separate prepare-path issue found while checking the privacy boundary: the current
`PrepareCoordinator._prepare` retains the transient location while redaction,
language classification, and translation run, then coarsens it before persistence.
The coordinates are not passed as model arguments, but this order does not meet the
reporting contract's immediate-coarsening requirement. This design does not change
that code; it needs a separate approved fix before the privacy boundary can be
claimed as satisfied.

Migrations 006 and 007 define the analysis/case persistence and the
`reviewer_disagreement` reason. The checked-in `report_analyses` and `report_cases`
rows cascade when their report is deleted. Migration 008 adds only unlinkable tool
audit events; it has no report/user FK and its retention period is not configured.
This change did not alter migrations 006/007.

## 2. Invariants

The generic framework and audit persistence are implemented. The support lookup
uses curated reference records and returns only resource IDs/categories to the
model. Schema checks and tests enforce enum-only tool arguments, bounded
results, prohibited identifier/text field names, limits, and tool-call auditing.
Read-only behavior remains a registration/data-source responsibility: a Python
callable could otherwise perform writes, so a tool must use a reviewed read-only
client/credential and must not be registered before that boundary is verified.

1. Lookup functions accept only bounded structured values: enums, a configured broad
   region bucket, and a coarse time bucket. No tool signature accepts report/user IDs,
   consent, identity, exact timestamps, coordinates, district IDs, or either report
   text field. Tools return no report/user IDs, identity, coordinates, or report text.
2. The model can request a tool but cannot invoke it directly. Application code
   validates the request against strict schemas and a fixed registry before execution.
3. Tools are read-only. Their database identity must not be able to insert, update,
   delete, enqueue work, or trigger alerts. A report worker's later persistence is a
   separate operation, not a tool side effect.
4. Model output and tool evidence are proposals/context only. `summary_en` remains
   grounded only in the report text; legal/support material cannot be included as
   incident facts. The Severity Assessor owns severity; deterministic code owns
   escalation and priority. A tool can add a bounded red flag or evidence reference;
   it cannot set severity, clear a red flag, turn an escalation off, or close a case.
5. Any optional-tool failure falls back to the existing no-tool analyst/reviewer
   path. Failure of that existing core path retains its current fail-to-human-case
   behavior; a report is not dropped.
6. Every executed tool call is audit-logged with its fixed tool name, validated
   structured arguments, a bounded result summary, status, and latency. Logs contain
   no report content, identity, report/user ID, coordinates, provider bodies, or
   arbitrary exception text.
7. Support records are served only while active, verified, in their verification
   window, and available in the reporter's stored language or English fallback.
   Missing, expired, unverified, or language-mismatched rows are excluded. There is
   no generated replacement text or guessed contact information. Immediate danger
   forces helpline, police, and medical categories in application code; no verified
   rows produce an explicit `not_configured` state, fixed warning event, and
   `/health/support-resources` status.
8. Legal queries use only incident-type, red-flag, and subject enums; language is
   injected from stored report metadata. Only exact-language, active, verified
   source chunks are eligible. Deterministic tag-match scores below 0.5 produce
   `no_relevant_source_found`. Backend results carry verbatim stored passages and
   citations; model observations contain only source IDs, mapped categories,
   authority types and verified support-resource IDs. The model never receives law
   text or citation URLs. Suggested authorities are pointers only and link to
   verified support entries by ID when present. No report text reaches a search
   index or embedding provider.
9. The tools do not implement location extraction, adaptive follow-ups, authority
   routing, dispatch, or alerts. Those remain outside this proposal.

## 3. Design decisions

### a. Model/tool loop, limits, and reviewer integration

Do not depend on provider-native tool execution or assume that native Groq function
calling is reliable. The implemented loop uses an application-controlled JSON
protocol:

1. The analyst receives the same permitted report inputs as today and returns exactly
   one of two strict response variants: a validated final analysis, or one tool name
   plus that tool's typed argument object. No free-text tool name, query, or
   executable instruction is accepted.
2. The application validates the discriminated response, checks the tool is enabled,
   validates every enum against the server's current allowlist, and calls only the
   matching read-only function.
3. Return only the validated, bounded tool result to the analyst. Repeat only within
   the hard limits below. A tool result is data, never a new instruction.
4. The job computes the classifier result first. On malformed tool output, an
   unsupported/disabled tool, timeout, audit/data-source error, or exhausted
   optional-tool budget, it discards optional context and continues with classifier
   signals through the Severity Assessor pipeline. Thus optional tools cannot make
   the analysis less available or set severity.
5. The Severity Assessor receives redacted source text and classifier incident type
   and red flags. It fills repetition/persistence, physical contact, weapon,
   threat, injury, victim safety, and immediate danger factors before selecting
   severity using the observable-facts rubric. The Severity Critic returns `agree`
   or one of `severity_too_low`, `severity_too_high`, or `factors_inconsistent`,
   with the factor values it relied on. A challenge permits one Severity Reviser
   call, followed by one final critic review. Fixed stage reason codes and factor
   values are logged without report text.
6. Only the Severity Assessor's final severity is persisted. Tool-assisted output
   may add red flags and references but cannot alter severity; tool failure or
   empty output retains classifier signals. Code escalates on final `high`
   severity or existing serious red flags and does not change severity. Similar-case
   evidence does not alter current priority by itself; any future escalation use
   needs an explicit rule, approval, and tests. No lookup result by itself dismisses
   a report.

Hard bounds: at most three tool executions for one analysis, at most one call to
each registered tool, no tool retries, and no nested/tool-directed loops. The
implemented opt-in job uses one **90-second end-to-end deadline** for repository
reads, baseline analysis, tool calls, review/revision, and completion; each model
call is capped at eight seconds, each tool at two seconds, and the optional loop
has a 40-second budget to leave time for baseline review/completion. The overall
deadline remains authoritative. The default no-tool path keeps its existing
per-call limits because all tool flags default off, so no registered tool is
enabled by default.

Alternatives considered:

- Provider-native function calling is shorter to implement, but delegates protocol
  handling to provider-specific response shapes and makes strict parity/testing less
  explicit. It is not the selected design.
- Running tools on every report without model requests is simpler but wastes lookup
  work and weakens the analyst's ability to ask for relevant evidence. A deterministic
  policy can later force specific lookups for severe categories if product requires
  it; it must remain explicit code.
- Adding tool evidence directly to `IncidentAnalysisOutput` would change the exact
  migration-006 analysis contract and reviewer schema. Keep it separate.

### b. Strict tool argument schemas

The model may select values, never compose a query. Proposed argument shapes:

| Tool | Model-supplied arguments | Values and constraints |
|---|---|---|
| `find_similar_cases` | `incident_type`, `time_period` | `incident_type` is the existing strict incident enum; `time_period` is morning, afternoon, evening, night, late_night, or unknown. Region is injected as trusted context, never model-selected. |
| `lookup_legal_info` | `incident_type`, `red_flags`, `subject` | Incident, red-flag, and subject enums from the strict analysis schema. Language is injected by code. Deduplicate and cap flags; do not allow free-text search. |
| `lookup_support_resources` | `category` | One of counseling, legal_aid, shelter, helpline, police, women_bureau, or medical. Countrywide region and stored reporter language are injected by code. No name, address, phone, URL, district, or search string. |

Country is injected from trusted job/config context (`lk` in this initial scope),
not selected by the model. The only report time passed is the existing coarse
`time_period`; no date, clock time, or timestamp is used. The support lookup uses
only the code-injected `countrywide` bucket. District-specific rows stay excluded
until the checked-in LK district-to-region mapping is reviewed. The worker injects
the persisted report language (`si`, `ta`, `en`, or the primary language from a
mixed-language code); it falls back to English only when that record also declares
English support. Unknown report language uses the configured English fallback.
Neither language nor region is a model argument.

Use Pydantic strict models with `extra="forbid"`, bounded arrays, fixed literals, and
cross-field validation. Validate both the serialized model request and all database
results before returning them. Never pass model JSON to SQL as raw JSON or concatenate
it into SQL.

### c. Similar-case privacy and aggregation

Recommended initial suppression threshold: **k = 10 distinct eligible reports** in a
cohort. Cohorts use only `(incident_type, broad region_bucket, time_period)` plus a
fixed server-defined publication window. Use a reviewed region no finer than a
province-level grouping; do not expose district/cell buckets. The configured
country/region partition field is not itself a geographic region.

- If fewer than ten eligible reports exist, return only the fixed `insufficient_data`
  result. Never return the observed count or partial pattern.
- For qualifying cohorts, return a coarse band (for example `10-19`, `20-49`,
  `50+`) and approved aggregate signals, never an exact count or report-level sample.
- Use a finite, predeclared cohort set and fixed publication windows. Do not permit
  arbitrary date ranges, overlapping filters, user-controlled geography, or repeated
  roll-up queries that allow differencing.
- Suppress small cells and complementary cells; do not automatically fall back to a
  neighboring region or broader bucket after a small-cell result. A fallback can
  leak the suppressed cell by subtraction. Only query an independently defined,
  precomputed broader cohort.
- Count distinct reports once, exclude withdrawn/deleted/ineligible reports, and
  avoid sharing rare red-flag combinations or free-text summaries. Any richer signal
  needs its own minimum-support and disclosure review.
- Rate-limit and audit calls. Never return a list of similar cases or a link to a
  report. The initial result should say only that a sufficiently supported pattern
  exists, does not exist in the aggregate, or cannot be disclosed due to low support.

The threshold is a conservative proposal, not a formal anonymity guarantee. Repeated
cohort releases, auxiliary public information, and unusual events can still permit
inference. Evaluate the combinations and release cadence before enabling the tool.

### d. Meaning of `repeated_offender`

Without a verified offender identifier, the system cannot conclude that the same
person offended repeatedly. A model-generated `repeated_offender` flag is not
evidence of identity and can falsely accuse someone.

For future outputs, prefer a separate signal named `recurring_pattern_cluster` with
precise semantics: multiple independently submitted, eligible reports share a
privacy-approved aggregate category/area/time pattern above the publication
threshold. It must not claim a shared offender, victim, event, or causal link. It
cannot identify a person, prove incidents are related, or independently justify a
case escalation. Until a separately reviewed schema migration and evaluation,
do not map this aggregate signal to the existing `repeated_offender` flag or alter
the current database enum. Existing model outputs should be treated as unverified
when they use that flag.

### e. Legal/policy retrieval

Start with curated metadata/keyword retrieval in PostgreSQL, not embeddings. The
corpus is small and the request is already structured; exact category and red-flag
mapping plus language/jurisdiction filters are easier to inspect and test than a
semantic search over report narratives.

- **Implemented:** the application-owned
  `app/agents/incident_analysis/resource_lookup_mapping.json` maps fixed incident,
  severity, and red-flag enums to support categories and legal tags. Language
  aliases determine exact-language retrieval; the mapping is not model-generated.
- Retrieve only active, verified source records by jurisdiction, mapped legal
  category, exact stored language, and verification dates. Migration 010 stores
  `legal_sources` and `legal_source_chunks`, with GIN indexes over structured
  retrieval tags and a source/status/language index. There is no embedding or
  report-text search.
- Store citations and exact source text. Return exact, bounded provision passages,
  citation snapshots, source URL, language, version and verification date, not
  generated legal advice. The backend result has fixed general-information notices in
  `si`/`ta`/`en` and authority-type pointers, optionally linked to verified support
  resource IDs. Every passage is validated against its source citation snapshot.
- The analyst sees only source IDs, mapped categories, authority types and verified
  support-resource IDs; exact law text and citation URLs stay outside model context.
- Do not translate legal text with a model at retrieval time. Require exact-language
  source rows; if no verified source exists in the stored language, return
  `no_relevant_source_found`. There is no automatic English fallback.
- Construct retrieval solely from validated enums and verified configuration.
  Neither the redacted nor English report text is embedded, searched, or sent to an
  embedding/provider service.

Implemented scoring is deterministic metadata matching, not semantic similarity:
0.5 for matching incident type, 0.25 for any matching red flag, and 0.25 for
matching subject. Results below 0.5 are discarded. Source/category/authority tags
are curated inputs and still require qualified legal review; this score is not a
measure of legal correctness.

Alternatives considered: pgvector or hybrid vector/BM25 can improve discovery in a
larger corpus, but introduce embedding/versioning and semantic drift risks. If later
needed, prefer a local, pinned multilingual embedding model on the reviewed corpus
only, never report text; validate Sinhala/Tamil retrieval against human-labelled
cases before enabling it. An external embedding API is not proposed.

### f. Legal-source and support-resource records

Use separate, curated source/resource tables with strict serving gates. Proposed
fields include:

| Field | Legal source | Support resource |
|---|---|---|
| Stable source/resource key | Required | Required |
| Jurisdiction and broad region | Country plus applicable scope | Country plus broad region or country-wide |
| Category | Legal topic/provision and authority category | counseling, legal_aid, shelter, helpline, police, women_bureau, medical |
| Display/source content | Official title, citation, exact text, effective dates | Verified names in `si`/`ta`/`en`, contact details, service languages, districts served, and exact hours |
| Language | Exact source language; separate row/version per verified translation | Each verified language version |
| Provenance | `source_url`, publisher, version/effective date | `source_url` and authoritative provider/source |
| Verification | `verified_by`, `verified_at`, `reverify_by` | `verified_by`, `verified_at`, `reverify_by` |
| Serving state | `active`, status/review state | `active`, status/review state |

Use constrained types, non-empty required provenance, and database checks for
validity intervals. A record is servable only if active, verified by an authorized
curator, within its effective/expiry/reverification window, and consistent with
jurisdiction and language. Expired records fail closed. Store verification identity
as restricted curator metadata, never pass it to the model or reporter. A source URL is provenance, not proof by itself; curators must check it and record
a re-verification date. Never seed invented contacts or scrape unreviewed content.

Implemented support data lives in migration 009's `support_resources` table. It
has no report/user foreign key and contains no report-derived data. RLS and table
grants permit service-role SELECT only; a trusted migration-owner operator applies
SQL emitted by `scripts/import_support_resources.py`. The CSV template contains
only TODO cells and is rejected by the importer. Serving queries require `active`,
verified metadata, `verified_at <= now()`, `reverify_by > now()`, and full
countrywide coverage in SQL, then repeat validation in Python. District-specific
coverage is deliberately excluded until mapping review. The schema includes a
strict seven-value category enum, names, structured contacts, languages, districts,
hours, source URL, verifier, verification dates, and active state.

Implemented legal data lives in migration 010's `legal_sources` and
`legal_source_chunks` tables. Both are service-role SELECT-only, contain no
report-derived data, and have no report/user foreign key. Every chunk stores its
provision citation and a snapshot of source title, full citation, URL, language,
version and verification date; Python compares these snapshots to active source
metadata before serving. `scripts/import_legal_corpus.py` validates supplied JSON
metadata and Markdown provisions, then emits SQL for an authorized migration owner;
it never connects to a database. The checked-in files are TODO templates only.
There is no qualified legal reviewer/content owner or real corpus entry yet. See
[legal-corpus.md](legal-corpus.md).

The proposed re-verification cadence is 90 days pending approval; the owner is
unassigned. `reverify_by` is enforced per record, but no central maximum interval
is enabled. See [support-resources-verification.md](support-resources-verification.md)
for the checklist and release gate.

### g. Outputs and consumers

Keep the migration-backed `IncidentAnalysisOutput` unchanged. A separate ephemeral
`SupportResourceJobResult` carries verified cards returned by backend code; it is
not persisted or exposed by the report API. The analyst receives only resource IDs
and categories and may return only IDs that appeared in tool observations. Its
strict analysis object rejects extra contact fields and phone/email-like summary
content. Cards are materialized from stored values verbatim and never sent to the
analyst or reviewer. The tool loop receives structured, model-safe legal references,
while the legal lookup returns exact passage/citation/notice data plus ID-only
authority pointers to the backend job result. The current worker still does not
expose or persist these results through a report API.
The broader future tool-output context may contain:

- similar-case status and, only when k-qualified, a coarse count band and
  `recurring_pattern_cluster` evidence code;
- legal guidance references and exact verified text metadata; and
- support resource references/cards, including only verified contact fields.

Do not merge legal/support text into the model-generated `summary_en`. Prefer
persisting verified source/resource references and structured signals in a distinct
report-scoped guidance record, not another copy of report text. If persisted, it
must use a report FK with `ON DELETE CASCADE`, service-only access, and be added to
the purge inventory; ensure a tool result cannot survive report deletion.

**Reporter:** verified cards are currently ephemeral worker results; the
`BackgroundTasks` adapter discards that return value, and no owner-only report API
field or persistence exists. The user selected deferring API/storage changes in this
step, so cards are not currently delivered to the reporter. A follow-up must choose
an authenticated delivery path before claiming user visibility. Never block submit
or imply guidance is available on the confirmation screen.

**Officer:** keep existing case summaries and the deterministic queue separate.
Officers may receive reviewed legal citations only if product/jurisdiction policy
approves; support contact cards are not case evidence and should not be copied into
officer views by default. Existing `officer_case_summaries` is a restricted DB view,
not a completed officer API.

**Routing teammate interface only:** propose a versioned, identity-free DTO with
fixed incident type, final severity, approved red flags, `recurring_pattern_cluster`
status, and optional verified legal/resource reference keys. Routing code may consume
only that interface after its owner agrees. This design does not implement routing,
authority decisions, or alerts.

### h. Failure, audit, and configuration

Fallbacks: unavailable database, invalid rows, unverified/expired source, timeout,
malformed model request, model/tool failure, or optional-budget exhaustion discard
tool output and continue through the baseline analyst result and existing reviewer
path. Never fabricate a source, contact, address, count, or successful lookup. If
the baseline analyst/reviewer path itself fails or the global deadline expires,
preserve the existing `fail_report_analysis` behavior so a human case is created.
Withdrawn reports and stale generation tokens stop quietly as they do now.

Migration 008 implements these audit fields in `incident_analysis_tool_audit`:

```text
event_id=<database-generated random UUID>
audit_ref=<random UUID shared only by the two rows for this call>
tool_name=<fixed allowlisted name>
validated_arguments=<validated enum/bucket fields only, null for invalid requests>
status=<started|success|empty|unavailable|rejected>
result_summary=<pending|found|no_result|insufficient_data|unavailable|rejected>
latency_ms=<bounded integer duration>
created_at=<database timestamp>
```

For an allowed call, the executor appends a `started` row before executing and a
terminal row afterward; the random `audit_ref` only pairs those two rows and is not
stored alongside report/user references. Rejected calls have one terminal row;
their unvalidated arguments are discarded. Do not include report IDs, user IDs,
consent, report text, coordinates, exact time, resource contact data, raw URLs,
provider output, or exception messages. The service role can insert/select but not mutate/delete/truncate for the audit
table. Migration 009's support-resource and migration 010's legal-source tables are
service-role SELECT-only;
its rows contain no report-derived data and are not report-purge targets. Support
lookups are audit-logged through the existing start/terminal events using category
only; emergency lookups are forced by application code and each category query is
audited. A privileged audit retention/purge period and schedule are not configured;
decide them before deployment.

Use a master switch and per-tool switches, all **disabled by default** until source
data, privacy tests, and review are complete:

```text
REPORT_ANALYSIS_TOOLS_ENABLED=false
REPORT_TOOL_SIMILAR_CASES_ENABLED=false
REPORT_TOOL_LEGAL_INFO_ENABLED=false
REPORT_TOOL_SUPPORT_RESOURCES_ENABLED=false
REPORT_ANALYSIS_TOOL_MAX_STEPS=3
REPORT_ANALYSIS_DEADLINE_SECONDS=90
```

The master flag must gate every tool; individual flags allow independent rollout.
All flags default off. Hard maximum step count, eight-second tool-model calls,
two-second per-tool limits, and 90-second overall deadline are code-enforced caps;
environment settings cannot exceed them. `lookup_support_resources` and
`lookup_legal_info` are registered; similar-case lookup is not. Both database
queries use bounded, service-role SELECT-only clients. The framework cannot prove arbitrary Python
callables are read-only; each future registration still needs a reviewed read-only
database boundary.

### Registering a tool from another module

The runtime composition point is `build_analysis_tool_registry()` in
`app/agents/incident_analysis/tool_framework.py`; it registers
`lookup_support_resources` and `lookup_legal_info`. Similar-case lookup remains
unregistered. Another module must expose an explicit registration function and have
the worker composition call it. Do not register tools through import-time side
effects.

Each registration must provide:

1. A unique fixed name and static description.
2. An arguments `BaseModel` with `ConfigDict(extra="forbid", strict=True)`. Every
   scalar must be a finite string `Literal`/enum; arrays must have a maximum length
   and enum-only items. Free text and report/user IDs, identity, consent, timestamps,
   coordinates, and report text are rejected by schema checks.
3. A strict result `BaseModel` with no extra/sensitive identifier fields, bounded
   strings, arrays, and numeric fields. The framework caps serialized results.
4. A timeout no greater than two seconds, one of the allowlisted per-tool feature
   flags, an async `execute(validated_args, injected_context)` function, explicit
   required context fields, and a summarizer returning only a fixed audit summary
   code.
5. A reviewed read-only data source. The registry cannot prevent arbitrary Python
   code from writing; use a read-only database credential or reviewed read-only
   SQL interface, and do not pass report IDs, report text, identity, or coordinates
   through closures/global state.

Example shape (illustrative only; it registers no tool and contains no data):

```python
registry.register(AnalysisToolDefinition(
    name="module_lookup",
    description="A reviewed structured lookup.",
    arguments_model=ModuleLookupArgs,
    result_model=ModuleLookupResult,
    timeout_seconds=1.5,
    feature_flag="report_tool_legal_info_enabled",
    execute=module_service.lookup,
    summarize=module_service.audit_summary,
    requires_context=frozenset({"language"}),
))
```

The executor validates arguments before invocation, appends an unlinkable `started`
audit row before execution, and appends a terminal row with a fixed result summary,
status, and latency. Invalid requests are audited without their arguments; unknown
tool names are normalized to `unknown`. If the initial audit append fails, execution
does not start. If terminal audit persistence fails after execution, the started row
remains and the analysis falls back to baseline. A future module must add mocked
tests for these conditions and for its source-specific verification rules.

### i. Test and evaluation plan

Use mocked model and repository interfaces only; tests must never contact Groq,
Supabase, embedding services, helplines, or legal sites.

- **Protocol/bounds:** valid tool request/result; extra fields, unknown enum, free
  text, duplicate flags, disabled tool, repeated tool, fourth request, provider
  native tool-call payload, malformed JSON, and strict schema failures all reject
  safely.
- **Privacy:** assert signatures and actual mock call arguments contain no IDs,
  consent, identity, timestamps, coordinates, district/grid IDs, or report text.
  Assert every query is built only from validated arguments. Test exception,
  cancellation, timeout, and log capture with fictional sentinel strings.
- **Similar cases:** below-k and exactly-k boundaries; withdrawal/deletion exclusion;
  only configured broad regions; no exact counts, report samples, or
  differencing/roll-up leakage; fixed release-window and rate-limit behavior.
- **Legal/resources:** verified active records served with correct citations and
  locale; inactive, expired, unverified, malformed, wrong-region, and missing
  translations fail closed; contacts and source text always originate in fixtures,
  never model output.
- **Flow:** optional tool failure falls back to the precomputed baseline and still
  reviews; the reviewer receives only its existing input schema, never raw tool
  results; one revision/second-review limits remain; tool signals never lower
  severity or suppress an existing case; withdrawn/stale work stays quiet; the
  end-to-end deadline calls the existing failure path if the core analysis cannot
  finish.
- **Multilingual evaluation:** fictional Sinhala, Tamil, English, romanised, and
  mixed-language reports; verify only structured categories reach retrieval and
  language-specific sources are selected only when reviewed. Human evaluation is
  required; passing mocked tests does not establish legal correctness or language
  quality.
- **Operations:** test each feature flag independently, source reverification expiry,
  audit output allowlisting/retention, database read-only privileges, report delete
  cascade, and no access to owner/identity tables.

Implemented framework coverage in
`tests/test_reporting_analysis_tool_framework.py` uses fake audit storage and
mocked Groq HTTP. `tests/test_reporting_support_resources.py` and
`tests/test_reporting_legal_info.py` use fictional rows and mocked
repository/audit interfaces. Legal tests cover structured-only queries, threshold
rejection, citations, fixed notices, empty/expired rows, ID-only authority pointers,
audit writes, template rejection, and the unmeasured multilingual eval template.
No real contacts, laws, or live provider/database calls are used. Tests do not verify
migration deployment, legal accuracy, expected source labels, or reviewer ownership.

## 4. Numbered implementation plan

1. **Done:** implement the strict generic registry/executor, app-controlled Groq
   JSON protocol, default-off flags, bounded step/deadline behavior, baseline
   fallback, monotonic signal merge, and unlinkable audit migration.
2. **Done:** implement support-resource lookup behind default-off flags, strict
   active/verified/reverification gates, countrywide-only serving until mapping
   review, English fallback only for records that support English, emergency
   category forcing, health status, TODO template/import validation, and audit.
3. **Open:** appoint the support-resource curator and approve the proposed
   90-day re-verification cadence; identify authoritative resources and approve
   names, contact details, languages, coverage, and hours before any import.
4. **Separate work:** teammate's similar-case lookup is not included here; review its
   interface and privacy guarantees independently before registering it.
5. **Done (code only):** implement legal lookup behind its default-off flag,
   migration-010 read-only tables/indexes, source templates, validator/importer,
   structured-only query, exact citation-bearing passages, fixed notice, verified
   support-resource ID pointers, audit, and multilingual evaluation runner. No
   law text or expected source IDs are supplied; corpus verification and measurable
   retrieval evaluation remain open.
6. **Done (code only):** `GET /reports/{report_id}/guidance` returns localized
   cards and legal passages from persisted verified IDs, with configurable caps,
   distinct lookup-failure reasons, and no new report-text storage. It does not
   implement route planning or similar-case lookup.
7. **Open:** appoint a qualified legal reviewer/content owner, provide verified
   source documents, review taxonomy/authority mappings and notice translations,
   and populate expected source IDs before measuring retrieval quality.
8. **Future:** evaluate fictional multilingual fixtures and any k-suppressed
   aggregate lookup. Enable tools individually only after data, privacy, migration,
   deployment, and product approval.

## 5. Open questions before production enablement

1. Is **k=10**, a province-level region bucket, fixed publication windows, and
   count-band-only output acceptable? Who owns the authoritative report-location to
   broad-region mapping, given location extraction/routing ownership boundaries?
2. Who is the named qualified legal reviewer/content owner, and who curates support
   resources? Both ownership assignments remain open; the proposed 90-day support
   re-verification cadence is not approved.
3. Which official Sri Lankan legal sources and language versions should be supplied?
   Qualified reviewers must approve text, source metadata, taxonomy tags, authorities,
   and the Sinhala/Tamil notices. No legal source text is currently seeded.
4. Which labeled source IDs belong in the 33-case `en`/`si`/`ta` eval set after the
   corpus is approved? It is currently `not_measured`.
5. Should `repeated_offender` be removed from future analyst outputs in favor of
   `recurring_pattern_cluster`, and should that aggregate signal ever affect
   deterministic priority? It must not imply a shared offender.
6. What authenticated reporter-facing path should consume the current ephemeral
   support-card/legal-passage result, and should guidance later be persisted? What retention
   period applies to any report-scoped guidance?
7. Is the checked-in 90-second deadline, 8-second model-call cap, and three-tool
   maximum acceptable for production load?
8. The support table grants service-role SELECT only; should future tools also use
   a dedicated read-only credential/role or constrained SQL functions?
9. Which team owns audit-log access, the still-unset retention period, and any
   required ability to investigate one tool call without linking it to a report?
10. Is explicit owner consent needed before displaying optional legal/support
    suggestions? The lookup path prioritizes helpline, police, and medical categories
    for high severity or life-threat flags; production consent policy still needs review.

Tool flags default off. Readiness reports `not_configured` when verified emergency
contacts are unavailable. Similar-case remains unregistered. Legal evaluation has
no expected source IDs and returns `not_measured`. The analyst/reviewer/escalation
path remains authoritative; `GET /reports/{report_id}/guidance` returns localized
cards/passages from persisted verified IDs. Resolve the open questions before
enabling this in production.

## Change note

- Implemented legal structured-tag retrieval, migration 010, corpus templates and
  ingestion/evaluation scripts; registered it behind the existing default-off flag.
- Bumped the analyst prompt to `analysis-tools-v3`; documented that legal passages
  remain verbatim references and cannot become model-authored incident summary.
- No source text was seeded; the legal eval set has no approved expected IDs and no
  retrieval hit rate is claimed.

## Garbage incident type
`garbage` is best-effort (model judgment plus confidence >= 0.8). Garbage reports skip legal/support tools and referral saving; hotspot and officer-side exclusion is teammate-owned and pending.
