# Integrity: report checking tools

## Required contextual follow-ups (Groq)

The new `context.py` tool is separate from the deterministic duplicate/spam tools.
It uses the configured backend Groq key/model during `/reports/prepare`, after
initial name/address redaction, supported-pattern rechecks, and translation.
Only the processed source and English copies reach this model. Incident Analysis
and route auditing are unchanged by this feature.

Groq returns an exact clock if explicit/unambiguous, an approximate period, and
street-light condition if explicitly described. Evidence quotes are checked
against the processed input and discarded; unknown/contradictory/provider-failed
findings are not invented. Numeric exact-time evidence is cross-checked, and
ambient darkness, nighttime, indoor bulbs or daylight alone cannot establish a
street-light condition. Model interpretation can still be imperfect; users can
edit their description and prepare it again. No extracted-detail confirmation
screen is added.

The final review shows single-choice follow-up chips only when needed:

- Missing time: Morning / Afternoon / Evening / Night / Late night, with the
  existing ranges shown. No default answer, Skip, or Don't know.
- Missing street lights: Working / Dim / Off or broken / No streetlights, only
  for a qualifying time. An exact clock overrides approximate period wording:
  17:30 that evening does not qualify; 05:00 does. The window is [18:00, 06:00).
  Without a clock, evening/night/late night qualify.

Users must complete the required answers before submission. Choosing a daytime
period hides the streetlight question; choosing evening/night reveals it if the
description has not already answered it. Groq failure uses the same required
manual choices. Already extracted details do not create extra questions.
The unconditional time-period chips were removed from the earlier When/where
step; existing optional exact-date/time inputs and location controls remain.
The old post-submit optional lighting menu is removed to avoid asking twice;
the other optional crowd/setting/transport details are unchanged.

Draft answers remain in memory, survive back/forward navigation, and are cleared
when the source description changes. Changing answers does not rerun preparation.
Create idempotency includes answers and uncertain retries keep the same request
key. Migration `010_required_report_context.sql` persists the assessment with
preparation and enforces/stores final answers atomically with report creation.
The backend ignores client-supplied approximate periods when its stored extraction
contains an exact clock. Original report text is unchanged and the extracted or
answered period/clock is saved in the existing report timing fields.

Apply migration 010 before using the new backend. Check newly submitted data in
`report_context_details`; `assessment`, `time_source`, `street_lighting` and
`lighting_source` distinguish extracted from answered details. The table has no
public/authenticated grants and uses the report's country/region and delete cascade.
The legacy post-submit follow-up round API/contracts are not used for this required
pre-submit questionnaire and Incident Analysis is not modified.

Tests: `test_integrity_context.py`, `test_reporting_required_context.py`,
`reportContext.test.ts`, and the report-screen tests. The migration and the optional
rollback SQL smoke script were syntax-checked; live SQL execution remains a
deployment check in a development database.

This implementation checks remaining identifier patterns, normalized exact text
matches, structural spam patterns, and missing structured information. It also
prepares follow-up question suggestions for confirmed gaps and chooses local
action recommendations using configurable rules. It does not
implement semantic similarity, translation, route audits, or final acceptance/rejection.
It also provides an explicit in-memory redaction/recheck tool for supported
identifier patterns; it never updates stored report text.
Identifier checks are deliberately partial: person names, addresses and other
unsupported identifiers still need an approved privacy strategy.
Other agents and orchestrator rules are unchanged. Reporting contracts and the
review UI now include the required context fields described above. The report
preparation pipeline now invokes the local redaction/recheck tool before storing
new preparation text; API request/response contracts remain unchanged.

## Decision layer

### Saved-report duplicate/spam integration

Migration `008_report_integrity_checks.sql` adds a durable pending row for every
new report in the same transaction as report creation. The backend lifespan
starts Integrity's `jobs.report_integrity_loop`, which polls every five seconds,
claims up to ten jobs per batch, and stores metadata-only results against each
report in `public.report_integrity_checks`. Apply the migration in Supabase and
restart the backend before testing NEW submissions. Older reports are not
backfilled. Set `REPORT_INTEGRITY_ENABLED=false` to disable this worker.

`agent.check_report_patterns(case_record)` performs the privacy preflight, loads
one shared history snapshot, then checks duplicates and spam. It does not run
missing-information tools, follow-up generation, Incident Analysis, the decision
layer, or any AI model. The existing before-save privacy flow remains intact.
The worker's payload contains only the report reference/scope/lease. It reads
the stored redacted source text with exact report ID, country, region and active
status filters, never an ownership/identity table or raw GPS coordinates.

The check row stores `state`, `attempts`, `flags`, and a `result` containing only
fixed statuses/reasons, privacy category/count summaries, duplicate references,
candidate counts/precision/truncation, and spam signal/count metadata. No
narratives, snippets, contact values, owner IDs, provider calls or error text are
stored in these findings. Personal-detail findings block comparisons; they do
not automatically rewrite an existing report. Names/addresses remain unassessed.

| State | Meaning |
| --- | --- |
| `pending` | Queued, including bounded retries after a tool/storage failure |
| `processing` | Claimed with a rotating 60-second lease |
| `completed` | Both pattern tools checked their available bounded evidence |
| `partial` | Pattern tools ran but burst history/metadata was incomplete or candidates were truncated |
| `blocked` | Supported personal details or blank text prevented comparison |
| `failed` | Three total attempts exhausted, including expired worker leases |
| `cancelled` | Report withdrawn; findings cleared |

Failures wait 15 seconds after attempt one and 30 after attempt two, then fail
on attempt three. Database leases reject late/stale completions, so multiple
workers or replayed submissions do not duplicate queue rows. Process termination
does not lose queued work. Withdrawal prevents further findings from being
written; report deletion cascades to its check row. Result references to other
reports are opaque internal metadata, never a public report list.

Duplicate matches can coexist with every spam signal. Five normalized matching
submissions within five minutes in a known shared grid/district can set
`possible_duplicate`, `possible_spam`, and `similar_report_burst` on the latest
report. Earlier reports are not retrospectively rescored. No flag changes a
report's `received` status, counts incidents, merges/deletes reports, bans users,
or proves fraud. History is bounded to the existing 500 same-scope candidates.

There is no new API response field or UI. For a phone test, submit a new report
in API mode, note its report ID, and inspect the corresponding check row in
Supabase after a few seconds. Use the same fictional text and known district
on five NEW reports to test the burst threshold. Idempotent retries of one
submission remain one report/job, not five. Missing time/location and a change
in wording can affect matches; links/repetition alone are heuristic signals.

The Python transport tests use fake database clients. A separate rollback-only
SQL smoke script is available at `tests/report_integrity_queue_smoke.sql` for
testing the migration in a development database; pytest does not execute SQL
against your Supabase project.

Call `IntegrityAgent.assess_report(case_record, completed_retries=0)` for the new
rule-based assessment. It returns an integrity-local `IntegrityDecision`, separate
from the existing shared `IntegrityOutput`. It performs the privacy preflight,
loads one validated history snapshot for the remaining tools, and uses
`decisions.decide_integrity()` to choose one recommendation while retaining all
duplicate and spam flags. There is no moderator dependency or model call.

| Priority | Finding | Recommended action |
| --- | --- | --- |
| 1 | Supported personal-detail patterns remain | `redact_and_recheck` |
| 2 | A tool failed | `retry`; `processing_error` when attempts are exhausted |
| 3 | Confirmed information gaps | `request_clarification`, with up to three candidate questions |
| 4 | Required checks or metadata are unavailable/incomplete | `retry`; then `processing_error` |
| 5 | No blocking tool finding | `continue_processing`, preserving flags and limitations |

A missing/route case gets `not_assessed`. Scope mismatch or invalid input gets
`processing_error`. Privacy findings stop history access and take priority over
all other work. A blank description can get a description question without a
history lookup. Missing information never creates questions for unknown fields.
Known gaps can get questions even if other metadata is still unassessed; an
actual tool failure takes priority over questions.

The result contains `action`, fixed `reasons`, all `flags`, candidate `questions`,
all `missing_fields`/`unassessed_fields`, `limitations`, and `retries_remaining`.
Possible duplicate and submission burst are independent flags, not rejection
actions. Neither duplicates nor repetition/links/bursts alone delete, merge,
ban, down-rank or reject anything. The existing spam thresholds remain
configurable using `SpamPolicy`; the decision layer does not turn them into
fraud probabilities or add overlapping signals into a score.

The narrative-assessment step is still pending. All results have
`text_assessment_required=True`: questions about empty structured fields may
already be answered in the narrative. They must not automatically be sent as
final questions. Likewise, alphabetic description presence does not prove that
a spam-flagged report contains useful incident details. Structural spam findings
carry `SPAM_USEFULNESS_NOT_ASSESSED`; a future text assessment must decide whether
a clearer description is needed. Names/addresses remain unassessed by the
privacy tool. `continue_processing` permits further local processing only;
`publication_allowed=False` on every result. It is not acceptance, complete
privacy clearance, a map-publication decision or permission to send unchecked
personal information to a model provider. Bounded/truncated history and unknown
metadata are explicitly disclosed in `limitations`.

Configuration example:

```python
from app.agents.integrity.agent import IntegrityAgent
from app.agents.integrity.decisions import DecisionPolicy

agent = IntegrityAgent(decision_policy=DecisionPolicy(
    max_retries=2,
    max_follow_up_questions=3,
    require_complete_information=True,
))
result = agent.assess_report(case_record, completed_retries=0)
```

`max_retries` defaults to two additional reprocessing attempts and applies to
both failed-tool retries and redaction/rechecks. The caller supplies and persists
`completed_retries` across attempts. At the limit, a persistent blocking failure
returns `processing_error`; a successful recheck can still continue. This method
does not loop, sleep, schedule jobs, or cache/increment a counter itself.
`require_complete_information=True` prevents unknown required metadata from
being treated as checked. Setting it to false permits local continuation with
explicit unassessed fields after the other tools ran; it never bypasses failures
or generates questions for unknown fields.

`execution="recommendation_only"` on every assessment result. The workflow still
needs to execute recommendations for already-stored reports, select/display questions after narrative
assessment, enforce follow-up rounds, process answers, attach duplicate references,
schedule bounded retries and expose processing errors. The local assessment
does none of those writes/actions. `run()` and existing shared message/decision
rules remain unchanged; this new method is not yet called by the report API or
orchestrator. That integration belongs to the workflow owner.

## How it works

1. `identifying_details.py` locally checks the case's already-redacted report for
   remaining supported identifiers. A signal or failed check stops this agent's
   history/duplicate/spam work; no report is rewritten and no model is called.
2. `history.py` reads the current active report and at most 500 previous active
   reports in the same country and region from the existing `reports` table.
   It uses the existing backend-only Supabase client. It selects redacted source
   text and incident metadata, never account identity, private ownership, raw
   coordinates, or joins. It performs no writes and keeps no report cache.
3. `duplicates.py` normalizes Unicode canonical equivalents, capitalization,
   and whitespace, and ignores punctuation when matching: each punctuation
   character becomes a space, so "1.5" never merges into "15". Wording is never
   changed, so negation still separates reports. Sinhala and Tamil vowel signs
   and joiners are kept. The spam checks still compare text with punctuation.
4. The checker ignores the current report, repeated candidate IDs, withdrawn
   reports, foreign scopes, and later submissions when received times are known.
5. Matching text is flagged only when comparable known metadata agrees: the
   same coarse grid/district, and incident instants within 24 hours by default.
   Date-only evidence allows neighbouring dates to cover midnight boundaries.
   Missing metadata or different location precision is labelled unavailable;
   it is never invented. Submission time is not used as incident time.
6. `spam.py` checks structural repetition, excessive links, and bursts of matching
   submissions. Both tools use the same validated history snapshot, so `run()`
   fetches history only once and performs no additional identity/database lookup.
7. `missing_information.py` checks description presence and the availability of
   saved incident time/location fields using the same history snapshot.
8. `IntegrityAgent.run()` returns the existing `IntegrityOutput`, using a fixed
   reason code. `request_reanalysis` remains false: this does not call or change
   Incident Analysis. Overall `passed` stays false because the rest of the
   model-based integrity assessment is not implemented. The CaseRecord decision is not changed.

The time window is an adjustable first-version heuristic, not a calibrated
probability. Cross-language paraphrases and reworded reports are outside
this version. Identical reports can be independent accounts of the same event;
a flag is a request for review, never proof of fraud or an instruction to delete,
merge, reject, or down-rank a report.

## Results

`agent.check_duplicates(case_record)` returns the integrity-local typed result:
status, candidate count, truncation indicator, and possible matches with opaque
report IDs and the time/location comparison precision. It returns no narratives
or account identity. These IDs are internal review references, not a public list
of other people's reports.

The existing shared message schema is unchanged. `run()` emits only one fixed
reason code, so report text and provider diagnostics are never put in messages
or traces by this check:

| Reason | Meaning |
| --- | --- |
| `POSSIBLE_DUPLICATE` | At least one relevant normalized exact match |
| `NO_DUPLICATE_IN_CANDIDATES` | No match among the supplied bounded candidates |
| `DUPLICATE_CHECK_NOT_RUN` | Current report/history not available, or loader disabled |
| `DUPLICATE_TEXT_UNAVAILABLE` | Empty, punctuation-only, or placeholder-only text |
| `DUPLICATE_CHECK_UNAVAILABLE` | Invalid scope, stale case text, configuration or lookup failure |

No match does not establish uniqueness across the whole database. When a search
has more than 500 eligible candidates, its truncation is explicitly disclosed in
the local result. Non-UUID scaffold report IDs do not trigger a database lookup.
The shared scaffold's stub marker stays unchanged for compatibility; the overall
integrity audit is still incomplete even though these tools run.

## Remaining identifying details

`agent.check_identifying_details(case_record)` runs a local, read-only check on
the current case report, including when no history loader is configured. It
reuses the existing `reports.service.redact` tool without changing that module
or Incident Analysis. Only replacement category/count summaries are retained;
the rewritten text, original values, snippets, offsets, hashes and diagnostics
are never returned, logged, or copied into agent messages/traces by this tool.

| Finding category | Supported checks |
| --- | --- |
| `phone_number` | Existing Sri Lankan numeric phone formats and supported English spoken-number forms |
| `email_address` | Existing email pattern |
| `nic_like_number` | Existing old/new NIC-shaped numeric patterns; not proof of identity or NIC validity |

The existing detector also recognizes Sinhala/Tamil numerals and preserves
already-redacted `[PHONE_1]`, `[EMAIL_1]`, `[ID_1]` and `[PERSON_1]` placeholders.
Those placeholders are not themselves evidence of remaining identifiers.
Occurrences are counted; the actual values are never included in the result.

The integrity-local `IdentifyingDetailResult` contains `status`,
`patterns_checked`, `findings` (category and count only), and
`unassessed_categories`. `possible_identifying_details` is true when a supported
pattern was found. Every successfully completed pattern check has status
`partial`, even if it finds nothing: person names, street addresses and other
identifiers are explicitly unassessed. Unsupported international phone formats,
obfuscated identifiers, and unrecognized spoken numbers may also be missed.
This is not a complete privacy clearance for downstream model processing.

| Reason from `run()` | Meaning |
| --- | --- |
| `POSSIBLE_IDENTIFYING_DETAILS` | A supported identifier-like pattern remains; review/redaction is needed |
| `IDENTIFYING_DETAIL_CHECK_UNAVAILABLE` | Scope mismatch, invalid input or detector failure |
| `IDENTIFYING_DETAIL_TEXT_UNAVAILABLE` | Blank text; no completed privacy check |
| `IDENTIFYING_DETAIL_CHECK_NOT_RUN` | No report was available for the check |

These signals take priority within this agent: it performs no history lookup,
duplicate comparison or spam check after a signal/failure. Direct calls to
`check_duplicates()` and `check_spam()` respect this same preflight. Reports
without supported patterns continue to those local deterministic tools, while
overall approval stays false and names/addresses remain unassessed.

This check does not alter other agents, graph ordering or upstream redaction.
In particular, it does not gate parallel Incident Analysis or establish that
another agent can safely send the text to a provider. That remains the report
privacy pipeline/workflow owners' responsibility. Existing route audit behavior
is unchanged, and no identifying detail is looked up in the auth/NIC registry.

Example without a database (fictional identifiers only):

```python
from app.agents.integrity.identifying_details import check_identifying_details

result = check_identifying_details("Contact person@example.invalid or 0770000000.")
assert result.possible_identifying_details
assert {item.category: item.count for item in result.findings} == {
    "phone_number": 1,
    "email_address": 1,
}
assert result.status == "partial"  # Names and addresses are still unassessed.
```

## Spam-pattern tool

The spam tool gathers review signals; it does not decide that a report is false
or a reporter is abusive. It uses the same already-redacted snapshots as the
duplicate tool and returns fixed signal codes and counts, never report text,
links, accounts, or other people's narratives. It uses no language model.

| Signal | Default threshold |
| --- | --- |
| `repeated_characters` | A run of at least 12 identical letters/digits, or runs of at least four identical letters/digits totalling at least 24 characters and covering at least 80% of the alphanumeric content; punctuation alone is excluded |
| `repeated_words` | At least 20 words with one word accounting for at least 80%, or at least eight words with two distinct words each occurring at least three times and together accounting for at least 80% |
| `repeated_passages` | A block of 4–12 words with at least two distinct words, repeated at least four consecutive times and covering at least 80% of the report |
| `excessive_links` | At least five HTTP(S) or `www.` links |
| `similar_report_burst` | At least five matching submissions, including the current report, within five minutes and in the same known coarse grid/district |

These are adjustable first-version heuristics, not calibrated fraud scores.
The grouped rules cover `aaaaaaaaaaaaaa bbbbbbbbbbbb cccccccc aaaaaaa`
and `cat cat cat cat dog dog dog dog`. They use the existing signal codes,
so no new database migration is needed. Single-word reports still use the
existing 20-word rule. Grouped-character size/total and the short two-word
minimum can be adjusted through `SpamPolicy`.

The mobile review screen checks both the original in-memory draft and prepared
source text for repetition using the default advisory rules, so preparation
cannot hide the original pattern from this advisory check. A visible warning
appears directly below the source-text box in a red shade before submission
whenever either copy is repetitive. Pressing Submit also shows a localized confirmation
only when a repetition pattern is found, with Edit report and Submit anyway.
Editing preserves the draft. Confirmation is scoped to the current account,
draft revision and preparation ID; it is not reused after edits or refreshed
preparation. Ordinary reports use the existing submission flow without a
dialog. The advisory helper does not send, persist or log report text and
does not inspect submission history. Custom backend policies can differ from
these frontend defaults.

The permanent names/numbers reminder has been removed from this screen. The
source heading is Your text unless the displayed source contains supported
personal-detail placeholders (PHONE, EMAIL, ID, PERSON, ADDRESS, PLATE or HANDLE),
in which case it is Your text with personal details hidden. This presentation
does not change personal-detail detection, redaction, or backend privacy checks.

Submit anyway uses the unchanged create-report API and idempotency handling.
It neither disables nor bypasses the background worker: the saved prepared
text is checked and the normal `possible_spam` and repetition flags are
persisted in `report_integrity_checks`. A warning is not automatic rejection.
URLs are counted as text; the tool never opens them. Redaction placeholders do
not manufacture repeated-word evidence. Short reports, urgent punctuation,
spelling, grammar, and Sinhala/Tamil/mixed-language text are not automatic spam
signals. Repetition can reflect fear, and bursts can be legitimate independent
reports of an incident. No signal deletes, rejects, merges or down-ranks reports.

Burst detection uses **submission timestamps**, not incident timestamps. It
ignores self-matches, repeated IDs, later submissions, withdrawn reports and
foreign scopes. It requires comparable known coarse locations and does not
turn district reports into map points. It cannot identify individual senders,
per-account spam, or coordinated accounts: no identity/ownership data is read.
For this version, "matching" means normalized exact text, not semantic similarity.

Call `agent.check_spam(case_record)` for a typed `SpamCheckResult`. The result
contains `signals`, `link_count`, `burst_report_count`, `burst_status`, and the
history truncation indicator. `possible_spam` is true if a review signal exists.

- `checked`: text checks ran and the available burst history was checked.
- `partial`: text checks ran, but burst evidence is missing/incomplete/truncated.
- `not_checked`: current report/history is absent, disabled, or withdrawn.
- `insufficient_text`: empty, punctuation-only, or placeholder-only text.
- `unavailable`: source, scope, validation, or tool failure; no clean result is claimed.

A burst count is only a lower bound in the bounded history. A result with no
signals does not prove honesty or uniqueness. Fixed `run()` reasons add these
codes while preserving the existing duplicate reason when no spam flag exists:

| Reason | Meaning |
| --- | --- |
| `POSSIBLE_SPAM` | At least one structural/burst signal, without a duplicate flag |
| `POSSIBLE_DUPLICATE_AND_SPAM` | Both tools found review signals |
| `SPAM_CHECK_UNAVAILABLE` | The spam tool failed after history was loaded |
| `POSSIBLE_DUPLICATE_SPAM_CHECK_UNAVAILABLE` | Duplicate signal exists but the spam tool failed |

The reason is a review signal only. Overall `passed` stays false while the
remaining integrity checks are pending, `request_reanalysis` stays false, and
the orchestrator remains responsible for all final decisions. The shared
message schema and all other agents are unchanged.

Example without a database:

```python
from app.agents.integrity.duplicates import DuplicateContext, DuplicateReport
from app.agents.integrity.spam import SpamPolicy, check_spam_patterns

current = DuplicateReport(
    id="report-current", country="lk", region="western",
    redacted_text=" ".join(f"https://example.invalid/evidence-{i}" for i in range(5)),
)
result = check_spam_patterns(DuplicateContext(current=current))
assert result.possible_spam
assert "excessive_links" in result.signals
assert result.burst_status == "not_checked"  # No submission time or area supplied.

# To adjust thresholds explicitly:
policy = SpamPolicy(link_minimum=6)
```

Pass a policy with `IntegrityAgent(spam_policy=policy)` when assembling the
background worker. No API, UI, database migration, or other agent change is
required for this tool.

## Redaction and recheck tool

`agent.redact_and_recheck(case_record)` creates a cleaned copy of the report text
using the existing `reports.service.redact` function, then runs Integrity's
supported identifier check on that copy. The original report/CaseRecord is
unchanged. There is no database access, history lookup, model call, logging,
automatic retry, follow-up change or call to another agent.

```python
from app.agents.integrity.redaction import redact_and_recheck

result = redact_and_recheck("Contact person@example.invalid or 0770000000.")
assert result.cleaned_text == "Contact [EMAIL_1] or [PHONE_1]."
assert result.supported_patterns_clear
assert result.status == "partial"
assert not result.privacy_cleared
```

The local `RedactionRecheckResult` has `status`, `cleaned_text`, `changed`,
replacement category/count summaries, and the metadata-only `recheck` result.
It always has `persistence="in_memory_only"` and `privacy_cleared=False`.

| Status | Meaning |
| --- | --- |
| `partial` | Supported patterns were rechecked with none remaining; cleaned text is returned |
| `identifiers_remain` | The recheck still found supported patterns; no text is returned |
| `insufficient_text` | Input was blank; nothing was checked or returned |
| `not_checked` | No report, or a route case outside this tool's scope |
| `unavailable` | Invalid input/scope, tool failure, invalid output, or failed recheck; no text is returned |

`supported_patterns_clear` is true only for `partial`. It never means complete
privacy clearance. Names, street addresses, unsupported phone formats and other
identifiers may remain in the copy. Existing placeholders are preserved, new
labels avoid collisions, and repeated values reuse a label with occurrence
counts. Normal text is preserved by the existing redactor. Already-clean input
returns the same text with `changed=False`.

The cleaned text is intentionally available as explicit result data. It is
hidden from debug `repr`, but serializing the whole result **does include the
cleaned narrative**, potentially with unsupported identifiers. Do not put that
result in logs, shared agent messages, traces, or public responses. No original
identifier values, snippets, or provider diagnostics are returned in metadata.
Input and output are limited to 10,000 characters, matching the existing checker;
placeholder expansion beyond that limit returns `unavailable` without a copy.

The tool itself performs no persistence. `assess_report()`/`run()` still check the
unchanged case and recommend redaction when appropriate. New report preparation
now calls the tool as described below; existing stored reports are not rewritten.
Other agents, shared schemas, tables, dependencies, UI and follow-up behavior
remain unchanged.

### Before-save report integration

The existing `/reports/prepare` pipeline now runs this sequence:

1. Initial supported-pattern redaction and the existing name/address redaction.
2. Integrity redaction/recheck of the resulting source text, before language
   classification or translation receives it.
3. Existing language processing; translated English text is separately redacted
   and rechecked before storage. English-only reports reuse the checked source.
4. Publish only the checked source and English copy as a ready preparation.
5. The existing preview displays those copies. Final submission consumes that
   preparation and stores the prepared text as the report.

A failed/unavailable recheck stops preparation with the existing safe,
retryable `PROCESSING_UNAVAILABLE` error (HTTP 503). It neither saves an unchecked
copy nor exposes tool diagnostics. Operation/lease metadata may already exist,
but no narrative is published on failure. Successful idempotent replays return
their existing preparation without another redaction or write; old preparations
and reports are not retroactively cleaned by this change.

Supported-pattern redaction itself uses no AI. The separate context extractor
uses Groq after the pre-existing name/address and language-provider steps.
Integrity's supported-pattern recheck does
not replace the existing name/address step or promise complete privacy clearance.
No additional background job or manual Supabase edit is needed for new reports.

To check on a phone, use API mode and the existing report flow with fictional
text such as `Contact person@example.invalid about the incident.` The review
screen should show `Contact [EMAIL_1] about the incident.` After final submission,
the new report's `redacted_source_text` should contain the placeholder. This
visible replacement is shared with the initial redactor; the integration tests
also verify Integrity runs and blocks storage when its recheck fails. Mock mode
does not exercise this backend pipeline.

## Missing-information tool

`agent.check_missing_information(case_record)` returns a local typed result with
`missing_fields`, `unassessed_fields`, `status`, and `needs_more_information`.
It checks three things:

| Field | Presence check |
| --- | --- |
| `incident_description` | Some alphabetic text remains after excluding placeholders and URLs; short and multilingual text counts |
| `incident_time` | A saved incident date, clock time, or broad period such as evening exists; an exact timestamp is not required |
| `approximate_location` | A saved coarse grid or district exists; an exact address is not required |

Missing and unavailable mean different things. Confirmed empty saved fields are
flagged as missing. Fields not supplied to the checker remain unassessed. It
never substitutes report submission time for incident time or country/region
for the incident location. Missing history does not imply missing information.
`checked` means every presence check ran; `partial` means some fields remain
unassessed. `not_checked` and `unavailable` never claim a completed check.

This is a **presence-only** tool. It does not understand whether a description is
clear, complete, truthful, or useful. It does not extract time/place from text:
"yesterday at the station" may exist in the narrative while saved structured
fields are empty. A later assessment must consider that text before deciding
whether to ask a question. The tool neither invents details nor automatically
sends questions, rewrites reports, rejects reports, or changes evidence quality.

Example without a database:

```python
from app.agents.integrity.missing_information import (
    ReportInformation, check_missing_information,
)

result = check_missing_information("Someone followed me.", ReportInformation(
    incident_time_provided=False, approximate_location_provided=False,
))
assert result.missing_fields == ("incident_time", "approximate_location")
assert result.needs_more_information
```

The agent reuses the same validated snapshot as duplicate/spam tools and respects
the identifier preflight. Empty text can be checked directly without a history
lookup. Older injected contexts can establish presence using their incident
date/time or coarse location, but absent metadata stays unknown. No additional
database query, dependency or migration is required; the existing `time_period`
column is included in the read-only selection.

`run()` adds `MISSING_STRUCTURED_INFORMATION` when there are confirmed missing
fields, or `MISSING_INFORMATION_CHECK_UNAVAILABLE` when this check fails after
history was loaded. Existing privacy, duplicate, and spam signals keep priority
because the shared output has only one reason. Call the local tool method to
inspect the actual field list. Overall approval remains withheld; model-based
assessment, follow-up decisions, and workflow integration remain future work.
Other agents, translation ordering, shared schemas and UI remain unchanged.

## Follow-up question suggestions

`follow_up.py` maps confirmed missing fields to fixed English questions:

| Missing field | Suggested question |
| --- | --- |
| `incident_description` | Could you briefly describe what happened? |
| `incident_time` | Roughly when did this happen? |
| `approximate_location` | Which area did this happen in? An approximate location is enough. |

Call `agent.suggest_follow_up_questions(case_record)` to run the existing
missing-information check and prepare suggestions. It respects the same privacy
preflight and uses one history lookup operation (the existing bounded current and
previous-report queries), with no additional query for question preparation.
No report or case is changed and nothing is retained between calls.

The local `FollowUpSuggestionResult` includes `status`, `suggestions` (each with
`field` and `question`), and `unassessed_fields`. Status preserves the source
check's `checked`, `partial`, `not_checked`, or `unavailable` meaning. A partial
check can still suggest a question for a confirmed gap; unknown fields never
produce questions. Disabled/failed checks produce no suggestions. There are at
most three unique suggestions, in description/time/location order, and no
report text, identifiers, or exception details are included in question text.

Every result explicitly has `requires_report_review=True` and
`delivery="suggestions_only"`. These questions are candidates for later review,
not questions that must be asked. The tool does not interpret the narrative:
"yesterday evening near the station" may already answer a question even if saved
fields are empty. Selecting necessary questions after considering the narrative
remains part of the future Integrity assessment.

```python
from app.agents.integrity.follow_up import suggest_follow_up_questions
from app.agents.integrity.missing_information import (
    ReportInformation, check_missing_information,
)

information = check_missing_information("Someone followed me.", ReportInformation(
    incident_time_provided=False, approximate_location_provided=False,
))
result = suggest_follow_up_questions(information)
assert [item.field for item in result.suggestions] == [
    "incident_time", "approximate_location",
]
assert result.requires_report_review
```

The method is available to the future assessment/workflow caller; `run()` and
its existing shared message remain unchanged. It does not set
Incident Analysis's `needs_follow_up`, issue question IDs/rounds, create database
question sets, translate questions, display/send them, save answers or trigger
reanalysis. Question delivery and answer processing remain the workflow owner's
responsibility. No other agent, shared schema, API, UI, migration or dependency
is changed.

## Try the checker without a database

```python
from app.agents.integrity.duplicates import (
    DuplicateContext, DuplicateReport, find_possible_duplicates,
)

current = DuplicateReport(
    id="report-current", country="lk", region="western",
    redacted_text="Someone followed me near a fictional bus stop.",
)
previous = DuplicateReport(
    id="report-previous", country="lk", region="western",
    redacted_text="  SOMEONE  followed me near a fictional bus stop.  ",
)
result = find_possible_duplicates(
    DuplicateContext(current=current, previous_reports=(previous,)),
)
assert result.possible_duplicate
assert result.matches[0].report_id == "report-previous"
```

A background worker can call `IntegrityAgent()` with the normal backend Supabase
configuration, or inject `history_loader=...` returning a `DuplicateContext` for
isolated use. A supplied context must match the case report's ID, scope and text.
The worker/orchestrator integration remains its owner's responsibility; no new
agent invocation is added to the report API here.

The loader converts complete local incident times using the system timezone
database. If it is missing (possible on Windows), the timezone is unknown, or
the local time is ambiguous, date-only evidence is used instead. Exact aware
incident timestamps can also be supplied directly in an injected context.

Run the focused tests from `project/`:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_duplicates.py tests/test_integrity_duplicate_agent.py tests/test_integrity_duplicate_history.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_spam.py tests/test_integrity_spam_agent.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_identifying_details.py tests/test_integrity_identifying_detail_agent.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_missing_information.py tests/test_integrity_missing_information_agent.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_follow_up.py tests/test_integrity_follow_up_agent.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_decisions.py tests/test_integrity_decision_agent.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_redaction.py tests/test_integrity_redaction_agent.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_reporting_integrity_prepare.py tests/test_reporting_prepare.py tests/test_reporting_create.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_integrity_background_patterns.py tests/test_integrity_jobs.py -q
```
