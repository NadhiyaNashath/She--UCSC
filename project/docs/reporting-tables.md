# Reporting database requirements for B

Status: this began as Step 3 database requirements. Migrations 004–007 implement the core reporting and analysis tables/functions described here. Migration 008 adds the service-role append-only, unlinkable tool-audit table. Migration 009 adds curated support resources. Migration 010 adds curated legal sources and passage chunks. Migration 011 adds `referral_categories`, `referral_resource_ids`, and `legal_source_ids` to `report_analyses` plus `save_report_analysis_references`. Both corpora contain no real entries; both lookup tools are registered behind default-off flags. Migration deployment, resource curator assignment, and qualified legal-review ownership are unverified or open. Similar-case lookup is a separate teammate change. This file remains a requirements/reference document, not proof that a particular deployment has applied or correctly configured the SQL. See [analysis-tools-design.md](analysis-tools-design.md), [support-resources-verification.md](support-resources-verification.md), and [legal-corpus.md](legal-corpus.md). Read [reporting-contract.md](reporting-contract.md) for current routes and [ARCHITECTURE.md](../ARCHITECTURE.md) for ownership. B owns tables, grants, RLS and database changes; D owns reporting and shared schemas; hotspot integration needs A and officer-query changes need C.

The audit table has no foreign key or report/user reference. Its random `audit_ref`
only pairs a call's append-only started/terminal rows. Service-role application code
has insert/select grants and no update/delete/truncate grant. No retention period or
automated privileged purge is configured; deployment migration state is unverified.

## Curated legal corpus (migration 010)

`legal_sources` stores one verified source/version/language record and its constrained
retrieval tags. `legal_source_chunks` stores provision text, a provision citation,
and a snapshot of source title, citation, URL, language, version and verification
date on every chunk. Chunks reference their source with `ON DELETE CASCADE`.
GIN indexes support tag overlap for legal categories, incident types, red flags and
subject; a source/language/status index supports active, verified source filtering.
There is no vector store or free-text report search.

Both tables hold curated source material only: no report IDs, user IDs, report text,
consent, identity, coordinates or report-derived data. RLS and grants allow the
service role SELECT only. Import SQL is emitted by
`scripts/import_legal_corpus.py` and must be reviewed/applied by an authorized
migration owner; the app cannot insert/update/delete corpus rows. No source has been
seeded and migration deployment is unverified. See [legal-corpus.md](legal-corpus.md)
for verification and evaluation gates.

## 1. Privacy and access boundaries

- `reports` has neither `user_id` nor `owner_hash`, nor copied account name/email. It holds only redacted source, English and permitted incident context. Never link `nic_registry` to any reporting table, query, agent or officer view.
- `report_owners` holds the private ownership association: report ID and `HMAC-SHA256(REPORT_OWNER_PEPPER, canonical_user_id)` as lowercase hex. Canonical user ID is the verified lowercase hyphenated UUID. No raw user ID, identity snapshot or report text belongs in this table. It exists only for owner status, additions, consent changes, withdrawal and deletion; never join it into officer queries, case records, agents, traces, maps or analytics.
- Only `reporter_identities` may link a report to an account UUID, and only under current sharing consent. A restricted backend identity resolver reads current account name/email at view time after officer authorization and jurisdiction checks. Do not copy these into reports, cases, events or response caches. Revoke future access by removing the link; this cannot undo what a person already saw.
- Raw text/transcripts, audio and raw coordinates never enter any table, temporary table, durable queue, WAL-bound payload, application log or database diagnostic. Raw coordinates end at the prepare handler's immediate coarsening boundary; downstream tools and storage receive only a district or coarse cell. Regex redaction precedes classification and translation. No provider request/response bodies or raw-content fingerprints are stored.
- All tables below carry immutable, non-null `country text` (lowercase two-letter code) and `region text` (1–64 characters). Validate both against country configuration, never infer them from GPS. Do not copy profiles' uppercase `LK` default: report contracts use lowercase `lk`. Every related record must match its report/draft scope.
- `REPORT_OWNER_PEPPER` follows the NIC pepper rules: backend-only, distinct name/value, at least 32 characters, required except explicit tests, no generated fallback, never in SQL, mobile config or logs. Python hash comparisons use `hmac.compare_digest`. The database stores the digest, never the pepper. This is pseudonymous linkage, not irreversible anonymity against someone holding the pepper and account IDs. Rotation needs a migration plan; do not rotate silently.

### RLS and grants

Require RLS on **every** table in this document. Phase 1 clients access reports through authenticated backend APIs only, not Supabase table APIs. Revoke table privileges from `anon`, `authenticated` and `PUBLIC`; define no client policies. Grant only the backend service role the required table operations. Service-role RLS bypass does not itself grant SQL table privileges. Deployment operators/database owners remain privileged: this design does not conceal data from them.

Private tables (`report_owners`, `reporter_identities`, `report_preparations`, idempotency and draft/operation state) have no officer/admin table API, views or generic query routes. An app `officer`/`admin` role is not permission to inspect private tables. Restrict backend query entry points and dependencies accordingly. Never expose an RPC accepting a caller-supplied owner hash/user ID; derive them from verified auth in the backend. Any future transaction RPC is backend-only: revoke default function execution from `PUBLIC`, `anon` and `authenticated`, grant narrowly to the service role, pin its search path and review any security-definer behavior.

For child records, use a parent unique key on `(report_id, country, region)` (the parent `reports.id` is exposed as `report_id` here) and matching composite FKs, or an equivalently enforced immutable scope constraint. Apply equivalent scope binding to draft/preparation references. Index FK lookup/delete paths. Authorization also checks role, owner and jurisdiction: a global service-role connection cannot rely on RLS to infer an officer's agency.

## 2. `reports`: identity-free original and lifecycle

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `id` | uuid, primary key, backend-generated | Report ID |
| `reference_code` | text, globally unique, 8–32 uppercase letters/digits/hyphens | Display reference, never an access credential |
| `country`, `region` | Required scope above | Immutable partition |
| `status` | text check `received` / `withdrawn` | Owner-facing lifecycle, not an analysis verdict |
| `received_at` | timestamptz, required, server time | Original acceptance time |
| `withdrawn_at` | timestamptz, nullable | Required exactly when withdrawn; preserves first withdrawal time |
| `source_revision` | integer, 1–2,147,483,647 | Prepared revision consumed at creation |
| `input_method` | text check `text` / `voice` | Copied from preparation |
| `subject` | text check `me` / `someone_else` | Incident subject, not an identity association |
| `redacted_source_text`, `english_text` | text, trimmed, 1–2,000 Unicode code points, no NUL | Immutable original content; no raw fallback |
| `language` | text check `si`, `ta`, `en`, `si_en`, `ta_en`, `unknown` | Classified confirmed redacted text |
| `language_source` | text check `detected` / `user` | Content provenance, never interface locale |
| `translation_status` | text check `translated` / `not_required` | `not_required` requires identical source/English text; 004 does not require language=en |
| `time_period` | text check morning/afternoon/evening/night/late_night/unknown, default unknown | Approximate period |
| `incident_date` | date, nullable | Preserve date-only input |
| `incident_clock_time` | time without time zone, nullable, minute precision only | No fabricated seconds/date |
| `incident_timezone` | text, nullable; required with clock time | Validate against country config before storing; schema syntax alone is insufficient |
| `location_kind` | text check district/coarse_point, nullable only when all location fields are absent | Required discriminator for every located report; server-owned |
| Location columns | Shared location shape below, all absent allowed | Configured district ID or a coarse incident point, never a district reference point |

**Shared location shape** for reports and preparations: nullable `location_kind` (`district` / `coarse_point`), `district_id text` (1–64), `grid_id text` (1–128), finite `centroid_latitude double precision` and `centroid_longitude double precision` in legal ranges, `resolution_m integer = 1000`. Enforce exactly one coherent shape: no location means every location column is null; district requires only district ID; coarse_point requires grid/centroid/resolution and no district ID. Reject raw `latitude`, `longitude`, accuracy, address, GPS timestamps/history and arbitrary JSON location fields. A range check cannot prove coarsening; only the reviewed server grid tool may produce the coarse columns. Build Step 2 implements the spherical-bands-v1 privacy grid (contract section 18). B/A still must align its versioned grid_id encoding and hotspot indexing; decimal-degree rounding is not a substitute. No coordinate examples are included here.

**Consumer/DB invariant:** district-only rows have location_kind=district, district_id present and every coordinate/grid column null. They count only in district-level totals. They are never report map points, hotspot clustering input, spatial minimum-count contributors or route-exposure input. No consumer may join district config and substitute an administrative reference point or spread a report over a district's cells. Only location_kind=coarse_point, with the complete server-generated coarse shape, is eligible for spatial processing; missing location is ineligible too. Enforce this predicate explicitly in B's eligible-input views/functions and A's hotspot/route selectors, not by merely testing whether a coordinate is non-null. Keep all lifecycle/integrity/jurisdiction checks as additional predicates. Administrative district reference points are not incident/report locations; four decimal places do not imply accuracy. District totals need separate labelled aggregation/privacy rules and must not leak ownership or be presented as point exposure.

Indexes: unique reference code; unique scoped parent key; `(country, region, status, received_at, id)` for lifecycle and jurisdiction filtering; scoped grid lookup for eligible aggregate membership. Spatial indexing is B/A's choice after the grid is agreed. Internal analysis/verification state stays in analysis tables, separately from owner status. No actor ID or preparation/draft ownership binding belongs on this row. Original content/context is immutable; only lifecycle columns may change. Additions never overwrite it.

Delete: hard deletion cascades through report-owned records below and removes downstream analysis/cases/membership under the reviewed FK plan. A restrictive legacy relationship must not block the promised deletion. The report has no FK to `auth.users`. Account deletion consequently does not automatically delete anonymous reports; see section 11.

## 3. `report_owners`: private owner operations only

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `report_id` | uuid, primary key, scoped FK to reports, cascade on report delete | Exactly one owner association per report |
| `owner_hash` | text, exactly 64 lowercase hex characters, required | HMAC of canonical verified account UUID; **not unique** (one owner may have several reports) |
| `country`, `region` | Required, matches report | Scope |
| `created_at` | timestamptz, required | Server time |

Index `(owner_hash, country, region, created_at, report_id)` for owner listing/status. No `user_id`, auth FK or copied content. Only owner API code may resolve this mapping, then fetch allowed report data; the mapping never enters officer/agent queries. Even when consent is shared, identity resolution uses the separate vault, never this hash. Account lifecycle cannot depend on an auth-user cascade here.

## 4. `reporter_identities`: current consented link

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `report_id` | uuid, primary key, scoped FK to reports, cascade | At most one current identity link |
| `user_id` | uuid, required FK to auth.users, cascade on account deletion | The sole permitted raw account link in reporting storage |
| `consent_id` | uuid, required scoped FK to that report's sharing decision | Current grant provenance |
| `country`, `region` | Required, matches report/decision | Scope |
| `created_at` | timestamptz, required | Grant time |

Index `user_id` for account-link deletion, plus the scoped consent FK. Enforce that the referenced consent belongs to the same report and says `share_identity`, and that the report is not withdrawn; creation/update must lock the report/current consent state. No name/email snapshot, NIC or report text. A revoked or withdrawn link is deleted in the same transaction as the consent event. History remains in `report_consents`, not a historical identity vault. Officer response caching must not preserve an old link; recheck consent on every identity view.

## 5. `report_consents`: immutable decision history

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `id` | uuid, primary key | Decision ID |
| `report_id` | uuid, scoped FK to reports, cascade | Report |
| `country`, `region` | Required, matches report | Scope |
| `decision_number` | bigint, positive; unique per report | Transactional order, not timestamp ordering alone |
| `choice` | text check anonymous/share_identity | Includes default anonymous at creation |
| `consent_notice_version` | text, 1–64, published version validated | Reviewed notice presented |
| `notice_locale` | text check en/si/ta | Notice language only |
| `decided_at` | timestamptz, required, server time | Decision time |
| `provenance` | text check create/user_change/withdrawal | Fixed internal reason; never arbitrary text |

Indexes: unique `(report_id, decision_number)` plus scoped parent key for vault FK. A report lock allocates order and keeps history/current vault state consistent. The latest numbered event is current; do not use a separately mutable boolean as authority. Every accepted new operation records an event, including repeated same-choice actions under a new idempotency key. A same-key retry records none. Withdrawal records anonymous using the current notice version/locale and withdrawal provenance. No user ID/owner hash/name/email. History is append-only until report deletion; do not claim permanent audit retention while promising deletion.

## 6. `report_preparations`: short-lived ready content only

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `id` | uuid, primary key | `preparation_id` |
| `draft_id`, `operation_id` | uuid, required | Opaque client operation identity, never an account UUID |
| `owner_hash` | text, required 64 lowercase hex characters | Backend-derived private owner binding; never `user_id` |
| `country`, `region` | Required | Bound draft scope |
| `source_revision` | positive integer with shared upper limit | Confirmed text revision |
| `generation` | bigint, positive, server allocated | Orders accepted prepare operations, including location-only edits |
| `input_method` | text check text/voice | Copied to report, not inferred later |
| `redacted_source_text`, `english_text` | text, shared 1–2,000 code-point limits | Ready results only |
| `language`, `language_source`, `translation_status` | Same checks as reports | Includes unknown/detected fallback; no provider body |
| `location_kind` | text check district/coarse_point, nullable only without location | Must match ready location shape; copied unchanged to reports at create |
| Location columns | Shared district/coarse_point shape only | No district reference point, raw coordinates or arbitrary request JSON blob |
| `created_at`, `expires_at` | timestamptz, required; expiry after creation | 005 defaults publication TTL to 86400 seconds (24 hours), checked at use regardless of cleanup timing |

Indexes: unique `(owner_hash, country, region, operation_id)`; unique `(owner_hash, country, region, draft_id, generation)`; `expires_at` for cleanup. Reference the scoped draft state below. Persist only after redaction/classification/translation succeeds within the synchronous deadline. No pending/failed preparations, unredacted input, transcript, audio, raw-coordinate columns, provider metadata or raw-input fingerprint. Consent/subject/time belong to create and are not frozen into this artifact.

**Consume once:** lock the private draft state and ready preparation in the same database transaction used to create the report. Check owner, scope, expiry, current generation/preparation ID, revision and absence of a committed draft binding. Insert report + owner + initial consent + optional identity + durable creation binding + idempotency outcome, and delete the used preparation before commit. Delete any other prepared content for that draft as well. If the transaction fails, the preparation remains available and no partial report survives. A transaction primitive is required: independent Supabase REST insert/delete calls are not atomic.

Delete expired rows with a bounded, monitored scheduled sweep; expiry denies use immediately, even if the sweep is late. Delete superseded content as soon as a newer prepare operation is accepted, used rows at successful create, and report-associated/draft artifacts during report deletion. A used preparation's content must not remain for the replay window: a private content-free creation binding remembers its ID/outcome instead. A same-operation retry of a still-unused ready preparation may replay that result until expiry; after consumption return the create outcome/conflict, never resurrect it.

**Edits:** text edits increment `source_revision`; location-only edits still need a new operation/generation. At acceptance of a newer valid prepare operation, atomically clear the current preparation pointer and retire prior ready content. A late older operation cannot publish or be consumed. New generation publication compares the current generation under lock. UI edits that have not reached the server are unknowable to it: the app must discard its local ready result and prevent create until re-prepared. Do not claim the database can invalidate an unsent edit. Preparing after a committed create cannot produce a second report for the same draft.

### Supporting private `report_draft_state` and operation claims

These are necessary content-free coordination requirements, not additional public APIs. B may combine physical storage with the idempotency/operation design if equivalent constraints are preserved.

Draft state columns: `owner_hash`, `draft_id`, `country`, `region` (composite primary key); `latest_source_revision integer`, `generation bigint`, `current_preparation_id uuid nullable`, `updated_at timestamptz`, `expires_at timestamptz`. Optional current-preparation FK uses set-null on preparation deletion and the same owner/draft/scope. No text, raw-input digest, coordinates, user ID or provider output. Never reset a live revision/generation backwards. Add unique `(owner_hash, draft_id)` so its country/region cannot change via a parallel scope record. Index expiry. Locks coordinate prepare acceptance, publish and create; consistent lock order avoids deadlocks. Expired/unsubmitted draft state may be purged with preparations/claims; committed draft uniqueness is retained separately below, so cleanup cannot permit duplicate reports.

Content-free operation claims need an operation UUID, operation kind, owner hash, draft/scope, state, bounded lease/expiry and outcome resource ID only. Index scoped operation uniqueness and expiry. If a prepare step fails, no report content, transcript, coordinates, hashes of content or provider output is stored; only this content-free operation claim (operation ID, owner hash, draft ID, scope, state, lease and expiry) may remain until it expires. In Phase 1, transcription is stateless: transcribe-related columns in `report_operation_claims` are unused, and no transcription claim, replay cache, transcript or audio is stored. No transcript replay cache, audio/checksum or raw content hash. The worker never completes prepare in the background: lease recovery enables explicit request retry only. Do not release a live claim while its execution can still publish; compare generation/lease token at commit. The applied `purge_expired_report_data` function deletes expired operation claims and draft state (as well as its other bounded expired rows); the app schedules it at startup and every 15 minutes.

## 7. `report_additions`: immutable post-submit details

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `id` | uuid, primary key | Addition ID |
| `report_id` | uuid, scoped FK to reports, cascade | Original report, never modified |
| `country`, `region` | Required, matches report | Scope |
| `created_at` | timestamptz, required, server time | Addition time |
| `kind` | text check tap_details/followup_answers/followup_skipped | Discriminator |
| `status` | text check ready | No partially translated rows |
| `question_set_id` | uuid nullable scoped FK to report_followups | Required only for follow-up answer/skip |
| `payload` | jsonb, strict corresponding schema | Typed tap values, or prepared redacted answers, or question-set/round skip reference |

Tap payload contains only the four bounded enums from the shared contract, at least one supplied. Answer payload has round (1–2) and 1–3 unique question IDs, each with either an issued option ID or redacted source/English/language/provenance/translation status; no original answer `text` and no question_set_id. The question-set ID is the separate private FK/RPC argument. Skip has only set ID and round. All addition payloads and issued-question JSON are limited to 8192 UTF-8 bytes by 004; shared schemas enforce that cap before persistence. Reject extra JSON keys recursively. Application validation is required; a bare jsonb column is not a privacy control. B should also enforce discriminator, required fields, bounds and uniqueness at the database boundary (normalized answer child rows are acceptable if they carry scope and cascade).

Indexes: `(report_id, country, region, created_at, id)` for cursor pagination; unique non-null `question_set_id` across answered/skipped additions to close a set once; FK index. Validate issued question/option IDs and report membership. Lock report and follow-up state before committing, reject withdrawn/deleted reports. Redaction/classification/translation happen before the transaction, in request memory with the shared deadline; commit rechecks lifecycle/round/lease. No unredacted intermediate rows. Redacted output expansion still has the shared text bounds.

## 8. `report_followups`: bounded issued rounds

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `id` | uuid, primary key | `question_set_id` |
| `report_id` | uuid, scoped FK to reports, cascade | Parent |
| `country`, `region` | Required, matches report | Scope |
| `round` | smallint check 1–2; unique `(report_id, round)` | At most two issued rounds |
| `state` | text check pending/ready/unavailable/answered/skipped/cancelled | Internal state, mapped to public FollowupState |
| `questions` | jsonb bounded array | 1–3 safe questions when issued/ready; none while pending/unavailable/cancelled |
| `created_at`, `updated_at` | timestamptz, required | Server times |
| `closed_at` | timestamptz nullable | Answered/skipped/cancelled terminal time |
| `generation_token` | uuid, required | Reject late/cancelled worker publication |

Question JSON follows the strict schema: UUID ID, prompt 1–500 code points, language si/ta/en, text/single_choice type, skippable=true; choice options 2–8 with unique bounded IDs/labels. Safety gates forbid identity/address-seeking or blaming questions; constraints alone cannot judge that. No raw model response, report transcript, identity or owner hash. Retain the issued safe question set for answered/skipped rounds until report deletion; do not replace it after answers exist.

Indexes: unique `(report_id, round)`; scoped parent key for additions; `(country, region, state, updated_at)` for bounded workers. Derive `rounds_used` from answered/skipped sets under a report lock; ready round must equal rounds_used+1 and cannot exceed 2. Retry generation for the same unconsumed round instead of creating another; GET never allocates it. Skipping counts as a used round. Public pending/unavailable/complete states expose no active questions; internal terminal states map to the contract summary. A round closes atomically with its sole addition. Agents read redacted content only, reference-only jobs carry scope/resource IDs, and late publication rechecks report lifecycle/token.

## 9. Private idempotency keys and durable creation bindings

| Column | Type / constraint | Meaning |
| --- | --- | --- |
| `id` | uuid, primary key | Internal operation record |
| `idempotency_key` | uuid, required | Opaque client header UUID, no identity/content |
| `owner_hash` | text, required 64 lowercase hex | Backend owner scope |
| `operation_kind` | bounded text enum create/details/followup_answers/consent/withdraw/delete/prepare | Operation namespace |
| `target_id` | uuid, required | Draft ID for create/prepare, report ID for later operations |
| `country`, `region` | Required | Immutable scope |
| `payload_digest` | text, 64 lowercase hex | Canonical **redacted/safe** payload digest only; no raw text/coordinate digest |
| `state`, `lease_token`, `lease_expires_at` | bounded enum + nullable uuid/timestamptz | Content-free claim and concurrency recovery |
| `result_kind`, `result_id`, `http_status` | bounded enum + nullable uuid/smallint | Reference/outcome, never serialized report/identity response body |
| `created_at`, `expires_at` | timestamptz, required | Proposed 24-hour replay/tombstone window (**OPEN**) |

Unique `(owner_hash, country, region, operation_kind, target_id, idempotency_key)` and expiry index. Same key/different safe canonical payload conflicts; live in-progress claims conflict with Retry-After. Mutation and committed outcome must share one transaction. Reauthorize at replay: re-read current resource/consent; no replay of deleted text or stale identity state. An expired lease is not proof a write failed; reconcile the committed outcome before retry. No arbitrary exception strings in persisted failure state.

**Durable content-free creation binding:** ordinary expiring replay rows are insufficient after used preparations are deleted. Require a separate logical binding with `owner_hash`, `draft_id`, `preparation_id`, `report_id`, `country`, `region`, `created_at`: unique owner/draft across scopes and unique preparation ID, matching scoped owner/report references. It contains no report content or user ID, is private and RLS-restricted as above. Keep it for the report lifetime, independently of the 24-hour operation replay expiry. It may be a dedicated table `report_submission_bindings` or a distinct non-expiring row type with equivalent constraints. Never put it on `reports`. Keep draft identity scope immutable, so changing country/region cannot bypass the one-report-per-draft rule.

Create serializes through draft state and this binding. Two concurrent keys/revisions cannot create two reports; the loser gets the existing owner-only outcome or the defined conflict, not an orphan. A consumed preparation ID remains distinguishable through this binding without retaining prepared content. On report deletion remove the live binding and text; a minimal deletion tombstone may retain only the opaque consumed draft/preparation IDs, owner hash, scope, fixed outcome and expiry for the bounded retry window. After tombstone expiry unknown preparations/drafts are not automatically recreated by replay; clients must never resurrect an uncertain deleted draft under a new key. Indefinite duplicate suppression for explicitly reused UUIDs after complete deletion is not promised.

## 10. Withdraw, delete, hotspots and workers

**Withdraw transaction:** lock the report and check owner; set withdrawn status/time once; append anonymous withdrawal consent; remove current identity link; cancel pending follow-up/analysis work via generation tokens; remove active hotspot membership; commit idempotency outcome. Preserve original report, redacted additions, consent history and owner mapping for her status/deletion access. No new additions, follow-ups, officer views or identity re-grants after withdrawal. Consent revocation and delete remain available. Withdrawal is not reversible in this contract.

**Current route boundary:** prepare/create, `GET /reports/{report_id}`, withdraw, delete, consent change, and tap details are implemented through the repository; transcription is implemented as a separate memory-only route. Follow-up question/answer routes are not built. The applied delete function cascades into `report_analyses` and `report_cases`, purges report-table records under its configured relational cleanup, and leaves its bounded tombstone. Independently persisted CaseRecord, trace, cache or external queue copies remain outside that cascade; see [report-derived-content-purge-inventory.md](report-derived-content-purge-inventory.md).

**Target delete transaction:** enforce ownership, remove live report and report-owned mappings/content: consent and identity, additions, follow-ups, creation bindings, associated ready preparations/operation artifacts, analysis/case content and report-scoped traces, and hotspot membership. Preserve only the bounded content-free deletion tombstone. Report-associated generic CaseRecord/trace JSON and caches must be found explicitly; FKs do not purge an embedded copy automatically. Required authority action retention must be settled with C/B/product, not silently used to retain deleted content/identity. No restrictive FK may make the owner delete route fail indefinitely.

**Hotspots/route exposure:** only currently eligible, non-withdrawn location_kind=coarse_point reports may contribute, regardless of old analysis acceptance. Remove membership immediately for withdraw/delete, mark affected cells/caches invalid in the same transaction and hide invalid aggregates from map/route/officer reads until recomputation. Then recompute counts/geometry, enforcing architecture's minimum **3 eligible reports**; below that show not enough data and remove the published hotspot. Derived locations remain coarse. Count distinct eligible coarse_point reports, not additions or district-only reports. District-only withdrawal/deletion updates only its district-level total; its reference point was never a hotspot/route/map input. Location-less reports never receive a synthetic point. Do not leave a stale aggregate published until a background job happens to run. B/A choose the atomic invalidation mechanism and bounded rebuild deadline (**OPEN**); do not invent a numerical purge SLA here.

External cache invalidation and enqueueing are not inherently atomic with Postgres. Persist a reference-only outbox/invalidation marker in the mutation transaction (scope, report/cell ID, generation, fixed event type; no text or identity), then deliver/retry. Readers must honor the database invalid flag before serving cached aggregates. Workers recheck existence/lifecycle/generation immediately before writes, do not upsert deleted reports, and cannot recreate a revoked identity or old preparation. Outbox storage also carries country/region, restricted grants/RLS, bounded retention and no dangling report-content copy. Choose FK/delete ordering so deletion can leave a content-free cache invalidation task without blocking purge.

## 11. Replacing the legacy `public.reports` safely

The earlier task describes a legacy table with `user_id`, restrictive deletion and 131 deleted rows. Those are **user-reported history, not verified live inventory or permission to delete more data**. No legacy reports DDL was found in the checked-in migrations. B must inventory live columns, counts (no row bodies), indexes, grants/policies, triggers, sequences, views/materialized views, FKs, functions, publications, consumers, backups and derived copies before planning the cutover. An empty live table does not prove caches/backups are empty.

1. Agree a maintenance window/write freeze and rollback plan with owners. Inventory and disable incompatible writers/background jobs; do not let old inserts recreate `user_id` or raw text during cutover. Backups of legacy identity/raw content need restricted handling and an agreed deletion/expiry policy; do not create a casually readable archive.
2. Design an identity-free replacement under a staging name with these constraints, scope, RLS and explicit grants; test it on fictional fixtures. No migration is supplied here. `CREATE TABLE IF NOT EXISTS` cannot transform the old schema safely, remove identity columns or replace restrictive FKs.
3. If live rows remain, decide with product/B whether lawful reviewed conversion is possible or whether separately approved deletion is needed. Never copy `user_id` into the new reports table, treat an old consent boolean as a versioned grant, or move old unredacted content directly into the new table. A missing ownership association cannot be invented. A historical account link may be converted to the owner HMAC only in a separately approved private backend process with the pepper outside SQL; it does not imply sharing consent. No assumption here authorizes processing legacy data.
4. Rebuild/repoint dependencies in a transactionally reviewed order. Replace old restrictive-delete FKs with report-child cascading cleanup or equivalent explicit transactional deletion. Update legacy views, functions, CaseRecord consumers, report_analysis/cases/hotspot references and permissions; do not use a broad `DROP ... CASCADE`. Preserve opaque report IDs where needed, verify referential integrity and scoped uniqueness, and ensure no reachable compatibility view exposes the old user link.
5. Cut over table names/writers atomically where practical, verify backend-only access and constraints, and invalidate old aggregate caches. Recheck policies/grants on the replacement: renaming does not transfer the old table's desired behavior. The core report routes are now implemented; follow-up generation/answers and report listing remain out of scope.
6. Remove the obsolete identity-bearing table/columns and restricted temporary artifacts only after explicit migration approval and verification. Do not leave an indefinite accessible `reports_old` archive. Rollback must freeze writes or use a privacy-compliant target; it must not restore a public user-linked table as a shortcut. Review backup/replica/log retention separately; dropping a table is not forensic erasure.

Account deletion remains a distinct **OPEN** lifecycle design. `reporter_identities.user_id` can cascade, but HMAC ownership cannot. Before destroying an account identifier, an authorized backend process can derive its hash to enumerate private owner artifacts, purge drafts/preparations and apply the agreed report deletion/retention choice. A direct dashboard auth-user deletion cannot perform that derivation automatically. Define this workflow and pepper rotation before release; never join NIC registry to solve either problem.

## 12. Architecture alignment and implementation gaps

| Existing architecture / code | Required alignment or unresolved detail |
| --- | --- |
| Earlier section 7 omitted private reporting coordination tables | Aligned in Step 5 with owner/preparation/operation/binding storage and immutable additions/follow-ups. B still must implement the design and decide legacy report_messages replacement; never duplicate raw content there. |
| Earlier section 8 coarsened only before map/authority | Step 5 aligns it with immediate coarsening inside prepare before **all** downstream tools/storage/errors/logs. The pure grid tool is implemented in Build Step 2; the actual prepare ingress boundary remains unimplemented. |
| Earlier section 7 treated service access as per-officer RLS enforcement | Step 5 clarifies that service-role access bypasses RLS: backend jurisdiction checks and a constrained query interface are required. Those checks remain unimplemented; a future narrower DB role/context may enforce them. |
| Existing CaseRecord/trace code can record component message content (Step 5 docs now prohibit narrative traces) | No owner hashes/vault links/raw content; use reference-only jobs and explicitly purge report-related copies. Redacted narrative retention in traces is also prohibited by the reporting contract. Keep only fixed codes/bounded metadata, not input/output bodies. |
| Agent loop cap is one feedback round | Two optional reporter question rounds are a different mechanism, not permission for extra agent loops. Keep both limits. |
| Speech/redaction wording and broad deterministic-tool list | Groq speech/translation adapters are wired into preparation; the separate post-submission analysis job uses Groq analyst/reviewer/reviser adapters. Model calls are bounded but not mathematically deterministic. ZDR and provider quality remain unverified. |
| Earlier reports router/service and shared CaseRecord stubs | The core prepare/create/lifecycle/tap-detail routes and transactions are implemented. The live analysis job is not the LangGraph/CaseRecord flow. Name/address redaction, route tests, and current report privacy tests exist; independent deployment and purge verification remain necessary. |

Other **OPEN/VERIFY** work: published en/si/ta consent notices; configured districts/partitions/timezones (**validate against country config**, syntax alone is insufficient); grid/projection; actual DB dependencies and legacy data history; agreed preparation/claim/replay/sweep/backup retention and purge deadlines; identity/account-deletion/pepper-rotation workflow; aggregate invalidation/outbox design; model quality, ZDR and operational memory/logging controls. The proposed 24-hour/15-minute limits are proposals, not installed settings. Database NUL/text-length checks, enum/JSON invariants, expiry and authorization must be tested with B's chosen implementation.

## 13. B's future acceptance checks

- Assert schemas/FKs contain no raw reporter ID outside the current consent vault, no NIC association and no raw content/coordinate columns. Verify country/region consistency on every child, including operation/private records.
- Test `anon` and `authenticated` table reads/writes and RPC execution are denied, service operations have explicit privileges, and officer query paths cannot resolve private ownership/preparations/keys. Check default privileges, views, functions and publication exposure too.
- Race two creates for one preparation and two preparations for one draft: one report, one owner/default consent, no orphan artifacts; used content is removed, durable private binding remains. Roll back each failed transaction stage. Retry after response loss and replay-row expiry without duplicating creation.
- Race older/newer revisions and location-only generations: older results cannot publish or create. Expiry denies immediately; sweeps delete expired/used/superseded prepared content and release no live producer incorrectly.
- Race consent revoke/view, follow-up answer/skip, withdraw/analysis and delete/late worker writes. No stale identity access, duplicate used rounds, third round or resurrection. Report deletion purges dependent JSON/case/trace copies as well as FKs.
- Verify withdraw/delete immediately suppress stale aggregate output, recompute distinct eligible counts and remove hotspots below three; retries/outbox recovery do not leak/report deleted content.
- Add prepare-handler integration tests for coordinate non-propagation and sanitized validation errors before implementing real ingress. The current schema-only checks cannot establish these runtime guarantees. Do not run migration/cleanup acceptance checks against live data without an approved execution plan.

Step 3 approved; Step 5 only aligns the architecture-gap wording above. Review before implementing migrations. No migration, endpoint, provider, schema, test-file or frontend change is part of this step.


## 14. Location discriminator follow-up and C's pagination note

Prepared/stored reports must use location_kind=district/coarse_point with mutually exclusive location columns. Absence of optional location means null kind/all location columns, never a third inferred location category. Shared schemas and migration 004 align the stored shape; verify the deployed schema and every spatial consumer still exclude district-only reports. No query/view/agent/map/cluster/route path may manufacture coordinates from a district reference point. District rows must not count toward the three-spatial-report threshold. Test absent/mismatched kinds and contradictory columns as well as withdrawal/deletion effects.

For authority owner C: reports routes allow **no query parameters**. Authority list routes alone may declare pagination names limit and cursor, with no other query parameter (including dependencies). limit is a bounded page-size integer; cursor is opaque/non-sensitive, never encoded report/personal content. C must add a registered-route/dependency inspection test that fails on any query name outside that two-name allowlist. Current authority country/region query filters conflict and need later owner-approved code alignment; derive jurisdiction from verified authorization. This document does not add tests or change routes.

eport_analyses.incident_type may be garbage (migration 012). Garbage analyses are auditable but normally have no eport_cases row.
