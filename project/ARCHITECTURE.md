# SafeStep backend architecture

This document is the shared context for everyone working in `project/`. Read it before writing code. It explains what the system is, how it is organised, who owns what, and the rules that must not be broken.

- **Status:** Phase 1 prototype. Auth and the core traveller reporting path are implemented: prepare/create/owner retrieval/lifecycle/tap-detail/guidance routes, reporting persistence (migrations 004–012), Groq preparation/analysis adapters, and a reference-only background analysis job. The generic opt-in analysis-tool framework, unlinkable audit table, default-off support-resource lookup, and default-off legal-source lookup are implemented. The configured demo database returned two active support rows and one demo-marked legal source; production curation and deployment are unverified, and support rows lack explicit demo metadata. Similar-case lookup remains unimplemented; follow-up generation/answers, Integrity and Route Risk processing, durable job delivery, and authority case APIs remain unimplemented or stubbed. Groq ZDR, migration deployment, and deployment logging/storage controls are not verified by this code.
- **Stack:** Python, FastAPI, LangGraph, Supabase (Postgres with PostGIS, Auth, row-level security), OSRM, Groq (Whisper whisper-large-v3 speech-to-text and Groq-hosted text translation/analysis).

---

## 1. What SafeStep is

SafeStep helps women and girls who travel alone make better-informed journey decisions, starting in Sri Lanka and designed to work in any country.

1. **Collect reports safely.** People report incidents anonymously or with consent, in any language, by text or voice. Personal details are removed before analysis.
2. **Verify them.** Reports are checked for duplicates, spam and manipulation. Serious cases go to a human authority reviewer. Only trusted reports reach the map, and only as aggregated area-level data.
3. **Turn evidence into journey advice.** Routes are compared by reported exposure and time cost, with the uncertainty stated.

SafeStep also provides live location sharing with an emergency contact and an SOS feature.

**SafeStep never claims a place or route is safe.** It can only say which option has the lowest reported exposure. Areas with too little data say "not enough data", never "low risk".

---

## 2. Architecture in one picture

```
 Clients
 +----------------+   +------------------+   +-----------------+
 | Mobile app     |   | Authority web    |   | Tracking page   |
 | (Expo)         |   | console (React)  |   | (contact view)  |
 +-------+--------+   +---------+--------+   +--------+--------+
         |                      |                     |
         +----------------------+---------------------+
                                |
 +------------------------------v-------------------------------+
 | FastAPI modular monolith  (project/app)                       |
 |                                                               |
 |  modules/journeys   modules/sos   modules/reports   modules/authority |
 |  modules/hotspots   modules/auth                              |
 |  core: config, db, auth, countries, i18n, logging             |
 +------------------------------+-------------------------------+
                                | enqueue_job(...)
 +------------------------------v-------------------------------+
 | Agents (background jobs)                                      |
 |  orchestrator (LangGraph)                                     |
 |    incident_analysis   integrity   route_risk                 |
 +------------------------------+-------------------------------+
                                |
 +----------+----------+--------+--------+-------------+
 | Supabase | OSRM     | Groq           | OSM places    |
 | Postgres | routes   | LLM + Whisper  | police, search|
 +----------+----------+----------------+---------------+
```

The API modules use their services and database interfaces; the live report-analysis worker uses the service-role repository and configured Groq adapters. Journeys also calls OSRM. SOS calls the places source. Groq Whisper is used for transcription, and Groq-hosted models are used for translation and post-submission analysis. Provider availability, model quality, and ZDR settings are deployment gates, not guarantees made by this architecture. Support and legal lookups are registered behind default-off flags and expose computed-on-request guidance via `GET /reports/{report_id}/guidance`; similar-case lookup is not registered.

---

## 3. Design principles

1. **Modular monolith.** One FastAPI app, one deployment, independent modules. Modules talk only through defined interfaces, so any module can later become its own service without a rewrite.
2. **Stateless API.** Nothing is held in memory between requests. State lives in the database, so the API scales by adding instances.
3. **Agents never run inside a user request.** They run as background jobs through `enqueue_job(name, payload)`. Today that wraps FastAPI background tasks. Later it can wrap a real queue without changing callers.
4. **Deterministic work is plain code, not agents.** Regex redaction, location coarsening, DBSCAN clustering and route-exposure scoring are tool functions. Bounded transcription, language classification and translation are also narrow tools, although model output is not deterministic. Full agents stay background-only.
5. **Safety rules live in code, not prompts.** See section 8.
6. **Country behaviour is configuration, not code.** Languages, emergency numbers, map region and routing region come from a country record.
7. **Shared contracts keep four people independent.** Build against `app/shared/schemas`, fixture case records and stub outputs. Do not wait for another person's module.

---

## 4. Folder structure

```
project/
  main.py                      app factory, mounts routers, CORS, health check
  requirements.txt
  .env.example                 variable names only, never secrets
  README.md
  architecture.md              this file
  app/
    core/
      config.py                settings (pydantic-settings)
      db.py                    Supabase/Postgres client factory
      auth.py                  JWKS verification, get_current_user, require_role
      nic.py                   pure NIC eligibility, canonicalisation and keyed hash
      countries.py             loads country records, get_country(code)
      i18n.py                  t(key, lang), locale loading, fallback to default language
      logging.py               structured logging, request id
    modules/
      auth/                    public traveller signup, authenticated profile
      journeys/                places, routes, scoring, live journey, share sessions
      hotspots/                DBSCAN job, grid cells, 3-report minimum
      sos/                     SOS events, police lookup, actions log
      reports/                 intake, consent, follow-up questions, redaction, voice
      authority/               cases, hotspots, actions, jurisdiction filter
        (each module: router.py, service.py, schemas.py)
    agents/
      base.py                  Agent base class, LLM client interface, tool registry
      incident_analysis/       agent.py, prompts.py, language_classifier.py
      integrity/               agent.py, prompts.py
      route_risk/              agent.py, prompts.py
      orchestrator/            graphs.py, rules.py, trace.py
    db/
      migrations/              tables, RLS policies, identity vault
    shared/
      schemas/                 case_record.py, agent_message.py, trace_entry.py, common.py, reporting.py
      countries/               lk.json (one file per country)
      locales/                 en.json, si.json, ta.json
  tests/
    test_health.py
    test_country_config.py
    test_locales_parity.py
    test_agent_interface.py
    test_decision_rules.py
```

### Import rules

- A module may import from `app/core` and `app/shared`. It must **not** import another module's internals.
- If two modules need to share something, put the contract in `app/shared/schemas` and agree on it with the other owner.
- Agents may use tool functions and shared schemas. They must not import API routers.
- Routers stay thin. Business logic goes in `service.py`.

---

## 5. Ownership

| Person | Owns |
|---|---|
| **A** | `modules/journeys`, `modules/hotspots`, `agents/route_risk`, mobile journey and live sharing |
| **B** | `modules/sos`, `agents/integrity`, `db/migrations` (all tables, RLS, identity vault), mobile SOS |
| **C** | `modules/authority`, `agents/orchestrator`, authority web console, `eval/` (datasets, baseline, benchmark) |
| **D** | `core/`, `modules/reports`, `agents/incident_analysis`, `agents/base.py`, `shared/`, authentication (including the NIC check), redaction, Groq Whisper and Groq translation, mobile app shell and reporting |

Changes to anything in `app/shared/` need agreement from all four owners, because every module depends on it. Open a short pull request, tag everyone, and avoid breaking changes.

---

## 6. Agents

### 6.1 Roles

| Agent | Owner | Judgement tasks | Tools |
|---|---|---|---|
| Incident Analysis | D | The classifier supplies incident type/red flags; the Severity Assessor owns severity using observable evidence factors, the Severity Critic challenges it, and one reviser may resolve a challenge before code decides escalation | Groq classifier, Severity Assessor, critic/reviser adapters; escalation from final severity and existing serious red flags |
| Integrity and Anomaly | B | Detects identifying details, finds semantic duplicates across languages, assesses evidence quality, detects spam and manipulation, analyses patterns over time and place, audits route advice | Similarity and anomaly checks, location coarsening, area report-count lookup |
| Route Risk | A | Weighs time cost against reported exposure for the user's mode and situation, explains uncertainty, recommends an option | OSRM routing, route-exposure scorer, hotspot data |

**Tools and adapters:** Groq Whisper transcription; regex/name-address redaction; script-first language classification; Groq-hosted faithful translation; location coarsening; and the live post-submission classifier, Severity Assessor, Severity Critic, and one-revision adapters. The assessor, critic, and reviser receive redacted source text only. `IncidentAnalysisAgent.run` remains a fixed-output reference agent used only by the agent-contract tests; the live report-analysis job is code-orchestrated, not a LangGraph run. Support-resource lookup and structured legal-source retrieval are implemented behind default-off flags. The configured demo database contains active support rows and a demo-marked legal source, but production curation is unverified. `GET /reports/{report_id}/guidance` computes localized guidance on request from persisted IDs. Similar-case lookup remains unimplemented. Model-backed outputs are bounded and validated, but are not mathematically deterministic.

### 6.2 The agent interface

Every agent implements the same method:

```python
def run(self, case_record: CaseRecord) -> AgentMessage: ...
```

An agent reads the fields it needs from the case record and writes **only to its own section**. It cannot gain tools by asking another agent.

### 6.3 The case record

`CaseRecord` is the schema-validated JSON handoff used by the legacy orchestrator. It is not the storage or input contract for the live report-analysis job, which reads its limited fields through `ReportAnalysisRepository`.

Trace entries may retain only fixed event/reason codes, sender/receiver, reference IDs, scope, timestamp and latency_ms. Never store report narratives (even redacted), audio, raw coordinates, private owner hashes, account/vault links or provider bodies in traces. The current scaffold content-based trace/CaseRecord interfaces need an implementation review before real reporting is enabled; do not treat them as approved content archives. Use fictional fixtures for replay; report deletion must purge report-scoped derived copies.

Example messages:

```json
// Incident Analysis -> case record (report r-102)
{"type": "physical_harassment", "severity": "high", "confidence": 0.62, "missing": ["time"]}

// Integrity -> Route Risk (route draft j-41)
{"verdict": "reject", "reasons": ["unsafe_claim"], "required": "use 'lowest reported exposure'"}
```

### 6.4 Live report-analysis flow

```
confirmed text -> prepare: redact -> classify language -> translate
   |                ready result is private and short-lived
create transaction: consume preparation; persist report/owner/consent
   |
201 newly created only -> best-effort reference-only background job
   |
read report's analysis-safe fields -> Groq classifier
   |                                   |
redacted source + classifier type/red flags -> Severity Assessor
                                                   |
                                           Severity Critic
                                           one revision/re-review
                                                   |
                                  final reviewed incident analysis
                                                   |
                                 one mapped lookup gate and policy
                                  /                         \
                    optional model tool loop       deterministic lookups
                                  \                         /
                                  persist analysis; open a human case
                                  when required by escalation_decision
```

The job payload contains only report ID, country, and region. Model input excludes those references, identity, consent, coordinates, and exact timestamps. The Severity Assessor owns severity; its factor values and fixed stage reason codes are logged without report text. Below the configurable confidence threshold, it runs parallel samples which the critic arbitrates. One challenge can trigger one severity-only revision. Escalation uses only final agent severity and existing serious red flags; reviewer disagreement or uncertainty alone does not escalate or rewrite severity. The support and legal tools are registered but their flags default off; see section 17. Analysis failure creates a human case; withdrawal and superseded work stop quietly. The job is best-effort, not a durable queue.

Only accepted, non-withdrawn reports join the aggregated map data, which DBSCAN clusters with a floor of 3 reports (see [docs/journeys-and-hotspots.md](docs/journeys-and-hotspots.md)). The Severity Assessor's final severity is an agent judgment; code deterministically escalates for final high severity or existing serious red flags.

### 6.5 Route graph

```
journey request (from, to, mode, time of day, max extra time)
   |
 OSRM candidate routes + exposure scores
   |
 Route Risk drafts advice (with uncertainty)
   |
 Integrity audits the draft
   |
 rejected? -> Route Risk revises once (not if the audit itself was unavailable)
   |
 still rejected? -> fixed template built directly from tool output
```

Advice is always worded as "lowest reported exposure", never "safe".

### 6.6 Decision rules

Decision rules live in `agents/orchestrator/rules.py` as a **pure function with a lookup table**, so they can be tested without any model. For example, high severity maps to escalate. Keep rules out of prompts.

---

## 7. Data model (overview)

The database is owned by B. This is the intended set of tables. Every table carries `country` and `region` columns from day one, so data can later be split by region without a schema change.

| Group | Tables |
|---|---|
| People | `users`, `profiles`, `roles`, `agencies`, `emergency_contacts` |
| Config | `countries`, `regions` |
| Journeys | `journeys`, `route_options`, `journey_points` |
| Sharing and SOS | `share_sessions`, `share_points`, `sos_events`, `sos_actions` |
| Reports (implemented subset) | `reports`, immutable `report_additions`, bounded follow-up state, `report_analyses`, `report_cases`, versioned `report_consents`; see migrations 004–007 |
| Analysis audit | `incident_analysis_tool_audit` (migration 008; unlinkable, append-only application events; retention open) |
| Private reporting state | `report_owners` (HMAC only), short-lived `report_preparations`, content-free draft/operation state, idempotency keys and creation bindings |
| Identity | `reporter_identities` (restricted vault); `nic_registry` (private auth-only duplicate prevention, never joined to domain data) |
| Evidence | `hotspots`, `hotspot_reports` (membership only) |
| Review | `report_analyses`, `report_cases`, `authority_actions` |
| System | `agent_traces`, `audit_log`, `places_cache` |

Key rules:

- A report **never stores reporter identity**. Identity lives only in the vault and is linked only if the user consented.
- Authority users act only within their authorized agency/jurisdiction: their own regions are the default view, and only there can they record decisions or see a consenting reporter's contact details. They may also open a read-only view of every region of their own country (cases and published hotspot areas, never identity or report text); see [docs/authority-api.md](docs/authority-api.md). Reporting tables are backend-only with RLS, no client policies and explicit revoked client privileges. A global service-role connection bypasses RLS and must enforce officer jurisdiction in reviewed backend queries; it does not supply per-officer RLS automatically.
- Hotspots are stored on grid cells (H3 or geohash) with `country` and `region`, so map queries stay fast as data grows.

---

## 8. Rules that must hold (enforced in code)

1. **Minimum 3 reports per hotspot.** Areas below this show "not enough data".
2. **Immediate report location coarsening** (about 1 km) inside prepare ingress before anything downstream receives coordinates. Only district/coarse location may reach tools, storage, maps or authority. Raw coordinates never enter logs, exceptions or validation responses. The spherical-bands-v1 grid and prepare location transformation exist, but the live coordinator currently performs text/provider work before coarsening its retained transient location; this ordering violates the rule and requires a separate code fix. Deployment logging, storage, and downstream spatial-consumer controls also require verification.
3. **Redaction first for text models.** Regex-redact confirmed text before classification/translation or background agents. The narrow exception is the Groq speech recognizer receiving transient audio to obtain the editable transcript; audio is never a text-model/agent input. User confirms/edits before redaction and translation.
4. **Bounded loops.** Analysis reviewer/reviser permits one revision; the optional
   analysis-tool protocol permits at most three tool steps and a 90-second overall
   deadline, but remains disabled while all feature flags are off.
5. **Wording:** advice says "lowest reported exposure". It never says "safe". "Unknown" is never shown as "low".
6. **AI output is labelled as an estimate** and shown separately from the user's own words.
7. **Authority never sees** raw report text, traces or the reporter's identity (unless the reporter consented to share identity). The system only recommends. The authority decides and logs every action with who, when and why.
8. **Raw NIC is never stored, logged, traced, echoed or sent to models/third parties.** Retain only a keyed hash in private `nic_registry` for duplicate-account prevention, plus verification status/timestamp. Never link or join the registry to reports, report_analysis, cases, hotspots or anything exposed to officers/admins. NIC format eligibility does not prove identity. No module outside auth may import/access the registry, and no API exposes it.
9. **No secrets in the repository.** Use `.env` locally and `.env.example` for names only.
10. **Fictional data only** in tests, samples and demos.

11. **Report ownership stays private.** reports never contains user_id or owner_hash. report_owners stores only the report association and HMAC owner_hash; it is never joined into officer queries or agents. Only a separate, current-consent reporter_identities link can resolve account name/email at view time. Revocation deletes that link; record every versioned consent choice, locale and timestamp.
12. **No server storage of unredacted report text, audio or raw coordinates.** Persist only redacted source and English. No request/response bodies, exception locals or provider bodies in diagnostics. An encrypted account-bound phone draft may hold her own unredacted text, never audio/raw coordinates; clear on successful submit/logout/Start over, no backup/sync. An unlocked signed-in phone can expose that draft.
13. **Provider release gate.** The project owner must confirm Groq organization/feature Zero Data Retention for transcription and text inference before real voice/model-bound text. Until confirmed use fictional voices and already-redacted fictional model-bound text only. A configured key is not ZDR confirmation. GROQ_API_KEY is backend-only; no fallback provider in Phase 1.
14. **Safe validation.** The app-wide RequestValidationError handler returns only declared field names and allowlisted error types; report-route tests cover the implemented endpoints. Signup preserves its pre-existing generic private validation response. `hide_input_in_errors` alone does not sanitize structured errors; proxy/APM/independent server logging still needs deployment review.
15. **Create once, append later.** Create returns 201 from one transaction consuming a ready preparation; owner/draft/preparation constraints and idempotency prevent duplicate reports. Tap details are implemented as immutable additions. Follow-up generation/answers (up to two future rounds) are not implemented. Those rounds do not increase the separate one-revision analysis-review limit.
16. **Withdrawal/deletion remove exposure evidence.** Immediately hide withdrawn/deleted report membership and stale aggregates, recompute and suppress hotspots below three. Delete report-owned content/links/derived copies; allow only bounded content-free retry tombstones. No late job may resurrect content.

Existing rules have tests in `tests/`. Runtime tests cover the implemented reporting subset; they do not prove deployed provider settings, database grants, native recording, proxy/APM behavior, or external retention. Do not weaken or skip those requirements.

---

## 9. Authentication and roles

- Roles: `traveller`, `officer`, `admin`, read only from backend-managed `app_metadata.role`.
- `core/auth.py` verifies Supabase JWT signatures using cached JWKS (RS256/ES256), expiry, issuer and audience `authenticated`. Legacy HS256 is rejected until explicitly configured. It returns id, email, role and nic_verified. Missing/invalid tokens return 401; wrong roles return 403.
- The default environment is `production`. Only explicit `APP_ENV=dev` permits `X-Dev-Role`. A supplied Authorization header never falls back to the stub. Authority routes require `officer`. Officer jurisdiction is a set of (country, region) rows in `officer_jurisdictions` (draft migration 015), checked inside every authority SQL function; an agency model is not yet defined. See [docs/authority-api.md](docs/authority-api.md).
- Public Supabase signups are disabled. `POST /auth/signup` accepts email, password, confirm_password, nic and optional name. It consumes an atomic per-IP rolling-hour attempt in Postgres, validates details, checks female NIC eligibility locally, computes its canonical keyed hash, discards raw/canonical NIC, creates an email-confirmed traveller via the backend-only admin API, inserts nic_registry, then inserts profiles (country defaults to `LK`). No client role or arbitrary user_metadata is accepted. Passwords require 8–72 characters, letters and numbers, and at most 72 UTF-8 bytes; passwords are never truncated. Supabase's official Auth implementation sets MaxPasswordLength=72 and compares Go string byte length: https://github.com/supabase/auth/blob/master/internal/api/password.go.
- Optional name is trimmed; missing/null/empty/whitespace-only is absent. A supplied nonempty name must be 1–60 characters after trimming or receives the same generic 422 as other signup validation failures. Only the backend maps it to user_metadata.display_name, never app_metadata. It has no authorization meaning. Signup still returns only 201 {id, email}; request bodies remain excluded from logs.
- CORS_ORIGINS accepts comma-separated explicit origins (whitespace trimmed, empty entries ignored); legacy JSON lists remain supported. Default is http://localhost:5173. Wildcard origins are rejected, credentials are disabled, and Authorization/Content-Type headers are allowed. CORS_ORIGINS appears as a name only in .env.example. Routes remain /auth/signup and /auth/me, with no /api/v1 prefix.
- Canonicalisation removes spaces and uppercases. Old `YY DDD SSS C + V/X` becomes `19 + YY + DDD + 0 + SSS + C`; new 12-digit format stays unchanged. Approved fictional pair: `955501234V` and `199555001234`. Hash using HMAC-SHA256(key=`NIC_HASH_PEPPER`, message=canonical NIC), lowercase hex. Both old/new forms produce the same hash. Python hash comparisons use hmac.compare_digest; database primary-key uniqueness is the authoritative duplicate guard, with no pre-check race.
- `NIC_HASH_PEPPER` is a backend-only SecretStr, with no default or generated fallback. FastAPI lifespan rejects missing or fewer than 32 characters in every environment except explicit `APP_ENV=test`. Tests supply a fictional pepper for signup. Configure a securely generated pepper in the ignored .env before starting; keep it stable and secret. Never put it in mobile configuration or the repository.
- NIC validation checks format, plausible birth year and female day encoding only; it does not prove identity. No checksum or calendar-specific day restriction is applied. Store nic_verified and UTC nic_verified_at in app_metadata, plus the timestamp in profiles; hash/user mapping lives only in nic_registry. Generic validation errors omit input entirely, including malformed JSON. Request logging captures metadata only and explicitly excludes signup body capture.
- B owns `002_nic_registry.sql`: nic_hash primary key; unique user_id foreign key to auth.users with cascading delete; RLS enabled, no client policies, client privileges revoked. Signup never reads/returns registry data. Concurrent losers delete only rows for their own new user_id, never the winning hash mapping.
- Registry unique violations return 409 `We could not create an account with these details. If you already have an account, please log in.` after cleanup, without identifying the NIC as registered. Registry failures (including uncertain committed inserts) remove registry rows by new user id and delete the auth user. Profile failures use the same cleanup; auth deletion cascades to registry/profiles. Cleanup retries transient errors up to three times per delete operation. Persistent failures emit only `signup_compensation_failed`, return 503 and require reconciliation. Duplicate email remains 409 `email already registered`; other provider errors are generic 503 responses. Upstream exceptions are not logged or chained into signup errors.
- `GET /auth/me` returns id, email, role, country using the verified subject to read profiles. It supports all three roles (officer/admin provisioning must also create profiles).
- Mobile login and refresh go directly to Supabase (`signInWithPassword`); logout is client `signOut`. No backend login, refresh, logout or session duration limits exist. Configure mobile persistent storage/refresh and Supabase session settings so sessions persist until logout; access-token expiry is still verified.
- `SUPABASE_URL`, `SUPABASE_SECRET_KEY` configure the backend admin client. `SUPABASE_PUBLISHABLE_KEY` is reserved for mobile/client configuration and is never substituted for the secret. The admin client has no user session or refresh state. Existing stub DB factory remains intact for other modules.
- B owns `app/db/migrations/001_profiles.sql`: profiles/RLS plus a small service-role-only rate-limit table/RPC. Apply before signup. Rate limiting fails closed if unavailable. Default `SIGNUP_RATE_LIMIT_PER_HOUR=5`; uses socket IP, ignoring untrusted forwarded headers. Configure trusted proxy handling at deployment so socket IP reflects clients. Rate buckets retain only IP hashes and hourly timestamps, never request details.
- Shared schema `Role` is a legacy stub alias and is not used by auth; updating shared contracts requires all owners' agreement. Canonical authentication roles currently live in core/auth.py.
- Never use real officer details in seeded/demo accounts.
- Operations should periodically purge inactive signup-rate buckets using the maintenance SQL comment in the migration. Cleanup stays outside signup transactions to avoid locking unrelated IP buckets.

---

## 10. Localisation

- Interface languages: the mobile app, the authority console and the tracking page use the same locale approach. Sri Lanka ships **Sinhala (`si`), Tamil (`ta`) and English (`en`)**.
- Locale files live in `app/shared/locales/`. `tests/test_locales_parity.py` fails if a key exists in one language but not the others. Untranslated placeholders use the marker `TODO_TRANSLATE`, which the test allows during development.
- Report/interface languages are independent. Text sends no language: classify redacted content script-first, then at most one 5-second fixed-prompt/no-tools/no-retry model call for Latin script only. Error/timeout yields unknown/detected without blocking prepare. Voice sends si/ta/en from a changeable interface-derived default; this does not itself set stored language. Store si/ta/en/si_en/ta_en/unknown and detected/user provenance.
- Agent output (route advice, follow-up questions, case summaries) is generated in the viewer's language and checked by the Integrity agent. The fixed-template fallback is translated per language.
- Keep one approved phrase per language for "lowest reported exposure" and "not enough data", and have the audit check for it.
- Authority users pick a language in their profile.

---

## 11. Countries and maps

A country is a JSON file in `app/shared/countries/` (for example `lk.json`):

| Field | Purpose |
|---|---|
| `code`, `name` | Identity |
| `default_language`, `enabled_languages` | Localisation (`si`, `ta`, `en` for Sri Lanka) |
| `emergency_numbers` | For example police 119 |
| `map_region` | Bounding box, default centre, default zoom |
| `routing_region` | Which OSRM instance serves this country |
| `enabled_travel_modes` | `walk`, `drive` |

`GET /config/country/{code}` returns this record. The mobile app and the console read it at start-up, so the same code shows Colombo or any other city.

**Adding a country needs only:** a new JSON file, new locale files, and an OSRM instance for its OpenStreetMap extract. No application code changes.

Map behaviour:

- Routing is one OSRM instance per region. Phase 1 runs a single Sri Lanka instance.
- Place search and police-station lookup are filtered by the country's region.
- Hotspots are stored on grid cells with `country` and `region`. The console loads the areas inside the user's jurisdiction by default, and every region of their country in its read-only whole-country view.
- The base map provider is a setting, and the map is wrapped in one shared component, so providers can change without touching feature code.

---

## 12. API surface (mixed live routes and stubs)

Several feature routes remain fixed stubs. Reporting routes listed below are the implemented subset of [the reporting contract](docs/reporting-contract.md); the legacy follow-up routes remain stubs. Routes have no automatic /api/v1 prefix.

| Area | Endpoints |
|---|---|
| System | `GET /health`, `GET /config/country/{code}` |
| Authentication | `POST /auth/signup` (public), `GET /auth/me` (Bearer token) |
| Journeys | `POST /journeys/search-places`, `POST /journeys/routes`, `POST /journeys/start`, `POST /journeys/{id}/location`, `POST /journeys/{id}/stop` |
| Sharing | `POST /share-sessions`, `GET /track/{token}` |
| SOS | `POST /sos/trigger`, `GET /sos/nearby-police`, `GET /sos/emergency-numbers` |
| Reports (live) | `POST /reports/transcribe`, `POST /reports/prepare`, `POST /reports`, `GET /reports/{report_id}`, `POST /reports/{report_id}/withdraw`, `DELETE /reports/{report_id}`, `PATCH /reports/{report_id}/consent`, `POST /reports/{report_id}/details` |
| Reports (legacy stubs) | `POST /reports/{id}/followup`, `POST /reports/{id}/consent` |
| Hotspots | `GET /hotspots` |
| Authority (role: officer) | `GET /authority/cases`, `GET /authority/cases/{id}`, `POST /authority/cases/{id}/actions` (reason required), `GET /authority/hotspots`, `GET /authority/actions` |

Live location sharing is an opt-in feature: it starts only when the user starts it, shows a visible "sharing is on" state, expires (default 30 minutes) and can be stopped at any time. The tracking link is tokenised.

---

## 13. Why this scales globally

| Phase 1 (now) | Later (planned, not built) |
|---|---|
| One API instance | Stateless instances behind a load balancer |
| FastAPI background tasks behind `enqueue_job` | Real queue and worker pool |
| One Supabase project | Read replicas, then regional databases (the `region` column is already there) |
| One OSRM instance for Sri Lanka | OSRM per region, chosen by a router |
| Hotspots computed by a job, stored by grid cell | Precomputed and cached per region |
| Sri Lanka with `si`, `ta`, `en` | More countries by config and locale files |
| One base-map provider | Provider chosen per country |

The first service to split out later is the agents (as a worker service), then journeys. Because modules only communicate through interfaces and shared schemas, the API surface and the clients do not change.

---

## 14. Working in parallel

1. **Pull, then work in your own folder.** Each person works on their own branch and their own folders (section 5).
2. **Build against stubs.** Use the stub endpoints and fixture case records. Do not wait for another person's module.
3. **Keep the interface, replace the body.** When replacing a stub, keep the route path, request model and response model unless you have agreed a change.
4. **Add tests with every change.** Run `pytest` before every pull request. The rule tests (section 8) must stay green.
5. **Save samples as you go.** Put example inputs and outputs in `samples/inputs` and `samples/outputs`, for the final submission.
6. **Keep the status honest.** In the README status table, mark each feature as live, mock or demo.
7. **Never commit secrets.** Check before every push.

### Stubs to replace (by owner)

| Owner | Replace these stubs with real code |
|---|---|
| A | Place search, OSRM routing, exposure scoring, live journey, share sessions, tracking page, DBSCAN clustering, Route Risk agent |
| B | Database migrations and RLS, identity vault, SOS trigger, police lookup, location coarsening, similarity and anomaly checks, Integrity agent |
| C | Authority API and console, LangGraph route graph, trace log, evaluation and baseline |
| D | Remaining auth/report privacy gates, reporting API and analysis-job evolution, report follow-up generation/answers, shared schemas and mobile reporting integration |

---

## 15. Known limitations (Phase 1)

- Synthetic data may not reflect how real reports are written. Results show behaviour, not real-world accuracy.
- Report counts reflect reporting rates as well as risk. A low count is not evidence of safety.
- The NIC check is a format check only and does not prove identity.
- A person with several NICs or someone using another woman's NIC is not stopped by this check.
- The NIC hashing pepper cannot be rotated without invalidating existing hashes. Raw NICs are unavailable for rehashing. Existing accounts from before the registry migration cannot be backfilled from discarded NICs and need a separately agreed re-verification flow.
- Auth creation and PostgREST inserts are separate network operations, not one transaction. Tests cover observed failures and races with mocks; process termination, ambiguous auth-create timeouts, or persistent cleanup outages can require operational reconciliation. No implementation can guarantee remote cleanup while the provider is unavailable.
- Gesture-triggered SOS works while the app is open. Background triggering needs native work and is future work.
- Report text may reach the model provider. Redaction reduces but does not eliminate this.
- SOS notification to an authority is opt-in and notification only. Nothing is dispatched, and users are always told to call the national emergency number for real emergencies.


## 16. Reporting implementation status and provider/privacy gates

Authoritative contract and implementation history: [API/privacy contract](docs/reporting-contract.md), [database requirements and migration alignment](docs/reporting-tables.md), [mobile mirror plan](../frontend/docs/reporting-contract-mobile.md). The core reporting routes, migrations 004–012, Groq adapters, classifier/Severity Assessor/Critic/Reviser job, default-off support/legal lookup tools, and `GET /reports/{report_id}/guidance` are implemented in the repository. The configured demo database contains test data, while production curation remains unverified. Follow-up question generation/answers, report listing, durable queuing, full Integrity/authority integration, mobile report screens, and similar-case lookup remain outside the live backend path.

The Build Step/Task paragraphs below are historical implementation snapshots. Use
the current status above and contract section 26 for runtime behavior. The
application-controlled protocol and audit writer are implemented; support and
legal lookup tools are registered but default off.

Voice uses Groq Whisper whisper-large-v3 audio transcription, verbose_json with segment avg_logprob/no_speech_prob and needs_review (guessed -0.5/0.6 thresholds, unverified). Capture mono LINEAR16 PCM in memory on the phone, at most 55 seconds and 10,000,000 bytes, upload once, wrap as WAV in backend memory, never write audio to disk or retry its upload. The existing demo/installed audio package does not establish native memory-only recording support. Always edit/confirm the transient transcript; trying another recognition language needs a new recording.

Prepare is synchronous: confirmed text -> regex redaction -> language classification -> faithful Groq-hosted English translation, under one approximately 30-second deadline, with a direct PREPARE_TIMEOUT error and no background prepare polling. Translate the redacted source without summarizing/softening, preserve placeholders/hedges and explicit detected-language context (especially romanised input). Show redacted source beside English labelled Machine translated; unknown remains unknown. Full analysis/integrity/follow-up agents run after submission in the background.

The names-only project/.env.example lists GROQ_API_KEY and REPORT_OWNER_PEPPER. No Google Cloud speech/translation project or credential-path settings are used. REPORT_OWNER_PEPPER is validated as a distinct backend-only stable secret of at least 32 characters outside explicit tests; rotation/account deletion still need a private lifecycle plan. Groq adapters are wired into preparation and post-submission analysis, but that does not confirm ZDR or establish model quality.

Known limitations: Sinhala/Tamil and mixed-speech transcription quality, romanised classification and faithful translation quality are unverified. Edit/confirm and side-by-side review are safeguards, not proof of accuracy; segment scores are not calibrated correctness probabilities. Regex/model redaction can miss identifying text. An unlocked signed-in phone can expose its encrypted draft. Timezone/country membership, external retention/backup purge, ZDR, native memory-only audio and deployment logging remain verification gates. See contract section 26 for current implementation status and [analysis-tools-design.md](docs/analysis-tools-design.md) for implemented-but-default-off lookup tools.


Build Step 3 implements the global safe-validation handler/shared diagnostic models and current-report-route leak tests (contract section 19). English spoken digits (zero/oh, one-nine, double/triple, plus-nine-four/nine-four prefixes and grouped speech) must be implemented/tested before voice transcription is enabled. Sinhala/Tamil words remain unsupported pending fluent review. The future comparison screen must clearly display redacted source, ask her to check for missed names/numbers, and state that redaction reduces but never guarantees removal. No frontend or district data is changed by this build step.


Build Step 4 populates 25 public Sri Lankan ADM2 reference centres in country config (sources/limitations: docs/sri-lanka-district-centres.md); existing en/si/ta labels remain marked for native review. Reference points are not certified geometric centroids or reporter coordinates. Report payloads, including text/transcripts/coordinates/report language/personal data, belong only in request bodies, never URLs. Registered report routes may declare no query parameters and only opaque ID path parameters; a regression test checks routes and dependencies. The earlier planned cursor/limit query transport is withdrawn; future body-based pagination needs agreement before implementation. Production access logs must be disabled/filtered and independent proxy/header/body/monitoring capture reviewed. No endpoint, persistence or frontend work is enabled by these config/docs changes.


Documentation clarification: prepared/stored reports use location_kind=district or coarse_point (null/absent only without location). District-only reports contribute solely to district-level totals; never map them as points, feed them to hotspot clustering/route exposure, or turn a configured administrative district reference point into a report location. Only eligible coarse_point reports supply spatial evidence and count toward the spatial three-report minimum. District reference points are administrative references, not incident locations; four-decimal representation does not imply accuracy. Manual map spot-checking is required before any district map display, and even reviewed references cannot be used as district-report incident points. Task 1 aligns shared schema discriminators; storage/consumer enforcement remains future work.

Authority owner C's pagination handoff: keep the complete no-query rule for reports routes. Authority list routes may optionally declare only limit (bounded page size) and cursor (opaque/non-sensitive). Require a registered-route inspection test, including dependencies, that fails on any other query parameter. Current authority stubs still declare country/region and need later alignment; this documents the requirement without changing routes/tests. Jurisdiction must come from verified authorization. See reporting contract section 21 and the table requirements.


Task 1 schema alignment: report outputs now use only coarse_point for the coarse location tag and require a matching server-owned location_kind when location exists. No-location outputs allow omitted/null kind. Updated tests/examples cover district/point/no-location and reject the obsolete tag; no routes or persistence are enabled. Authority country/region query parameters remain unchanged for C's later alignment.


Task 2 implements bounded English spoken-digit phone redaction in the existing pure redact tool: expanded 9/10-digit maximal runs, complete 94/0094 international forms, zero/oh/o, one-nine and double/triple, with whitespace/comma/hyphen grouping and um/uh/erm fillers. Complete spoken/numeric equivalents reuse PHONE_n; metadata contains type/count only. Short ordinary digit phrases survive. Sentence-split numbers, cardinal tens/hundreds, unsupported interruptions/mixed word-numeral forms and Sinhala/Tamil words remain limitations; long unrelated numeric-word sequences can be false positives. See reporting contract section 23 for exact rules and tested borderline results. No voice route, provider adapter, frontend, migration, persistence or dependency is added; Task 3 waits for approval.


Historical Task 3 note: the adapters were initially unwired. Subsequent implementation connected Groq transcription/translation to preparation and the Groq analyst/reviewer/reviser to the background report-analysis job. Tests mock provider HTTP; no live inference or ZDR verification is implied. See reporting-contract section 25 for provider limits and section 26 for current implementation status. Spoken redaction now has the narrow punctuation join and twelve-digit ID rules; old spoken V/X NICs remain unsupported.

## 17. Analysis tools: framework and two tools implemented

The generic, opt-in framework is implemented in
`app/agents/incident_analysis/tool_framework.py`, its service-role audit writer is
`app/agents/incident_analysis/tool_audit.py`, and migration
`008_incident_analysis_tool_audit.sql` defines unlinkable append-only audit events.
It uses an application-controlled JSON protocol (not provider-native tool
execution), strict enum-only argument schemas, strict bounded result schemas, at
most three tool steps, per-tool timeouts capped at two seconds, and a 90-second
overall deadline on the opt-in worker path. The classifier result is retained on
optional-tool failure. Tool-assisted output may contribute red flags and references,
but never severity. The Severity Assessor owns severity; the Critic may challenge
it and one reviser may change it. Deterministic code escalates from final agent
severity or existing serious red flags and never adjusts severity itself.

**Two tools are registered:** `lookup_support_resources` and `lookup_legal_info`,
each behind the master and its per-tool flag, all default off. Support lookup uses
curated LK records, code-injected countrywide scope and stored reporter language;
the model sees resource IDs/categories, never contacts. Legal retrieval uses the
structured incident type, final severity, red-flag and subject enums plus code-injected
language. It selects active, verified source chunks by reviewed tags and exact
language, applies a deterministic 0.5 tag-match relevance threshold, and returns
verbatim passages, citations, fixed notices, mapped categories and ID-only
authority pointers. `GET /reports/{report_id}/guidance` returns localized,
ephemeral guidance from persisted verified IDs. Final analysis selects support
categories and legal tags from
`app/agents/incident_analysis/resource_lookup_mapping.json`. The mapping applies
to both the model tool policy and deterministic lookup; garbage and unknown
analysis below 0.5 confidence skip both. High severity and life-threat red flags
put helpline, police, and medical resources first. Guidance limits are configured
by `REPORT_GUIDANCE_RESOURCE_LIMIT` (default 5) and
`REPORT_GUIDANCE_LEGAL_PASSAGE_LIMIT` (default 3), and `lookup_failed` is distinct
from an empty match (`unavailable`). Legal passage demo markers come from source
title/citation metadata. Support-resource records currently have no demo marker
in their row schema or source CSV, so guidance cannot label them as demo without
adding explicit source metadata.
Both lookup result types are ephemeral backend data; only verified reference IDs
are persisted with the analysis. Similar-case lookup is being built separately by
a teammate.
District-specific support serving stays disabled until the district-to-region
mapping is reviewed. Migration 010 is checked in but deployment is unverified.

The audit table has no report/user foreign key or report-derived correlation key.
Each call uses a random reference only to pair its started and terminal audit rows.
The application role can insert/select but cannot update/delete; a retention period
and privileged purge schedule remain open, and deployment migration state is
unverified. The framework cannot prove a registered callable is read-only: future
registrations must use reviewed read-only data access and satisfy the design's
privacy gates. See [analysis-tools-design.md](docs/analysis-tools-design.md) for the
registration contract, controls, remaining work, and open questions. No routing,
follow-up, or alert behavior is implemented here.

## Garbage incident type

garbage marks meaningless report text and is not escalated unless a red flag is present. Detection is best-effort (model judgment plus confidence >= 0.8; lower confidence downgrades to unknown). Hotspots leave garbage out unless a review confirmed it; officer-side exclusion is teammate-owned and pending.
