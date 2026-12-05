# SafeStep Phase 1 backend

Owner D: backend setup and shared integration documentation. SafeStep is a safety platform for women travelling alone, starting in Sri Lanka. First time here? Start with the [main README](../README.md). Live: traveller authentication (Supabase Auth and profiles), emergency contacts, SOS calls and SMS location links, report preparation, submission, history and guidance, and background report analysis. Owner A's journeys, sharing and hotspots modules are live: OSRM routing, Photon place search, exposure scoring, DBSCAN hotspots, tokenised share links and the Route Risk agent with its Integrity audit (see [docs/journeys-and-hotspots.md](docs/journeys-and-hotspots.md)). The authority console API serves the incident-analysis worker's escalated cases and the published hotspot areas to officers once migration 015 is applied ([authority API](docs/authority-api.md)). SOS alert dispatch, nearby police lookup and the older report follow-up and consent routes are still stubs.

## Run locally

Use Python 3.11 or later; verification used Python 3.12 on Windows. From the repository root, create a fresh environment using a working Python installation:

```powershell
cd project
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Configure the required settings in `.env` before startup (see Configuration below). For subsequent starts, run this from `project/`:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

| Part | Why it is used |
| --- | --- |
| `.\.venv\Scripts\python.exe` | Uses the backend's installed dependencies without requiring virtual-environment activation. |
| `-m uvicorn` | Runs Uvicorn with that same Python interpreter. |
| `main:app` | Imports the FastAPI object `app` from `main.py`. Run from `project/` so Python resolves this module and its imports. |
| `--reload` | Automatically restarts on code changes during development. Omit it for production. |
| `--host 0.0.0.0` | Listens on all interfaces so Expo Go on a physical phone can connect over the LAN; the loopback default is reachable only from this computer. |
| `--port 8000` | Explicitly fixes the API port to match the frontend configuration; 8000 is also Uvicorn's default. |

If the `py` launcher is unavailable, substitute the executable path of your installed Python. The pre-existing `project/venv` points to an unavailable Python executable in the inspected workspace; it was left untouched. The commands above create a separate environment.

On macOS/Linux:

```bash
cd project
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
# Configure .env before starting.
.venv/bin/python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Open [health](http://127.0.0.1:8000/health), [Swagger docs](http://127.0.0.1:8000/docs) (`APP_ENV=dev` only), or [Sri Lanka config](http://127.0.0.1:8000/config/country/lk). The existing `/` greeting and `/health` status remain available. Health checks process liveness only and do not test external dependencies.

These links work on the backend computer. A physical phone must use `http://<computer-LAN-IP>:8000` as `EXPO_PUBLIC_API_BASE_URL` in `frontend/.env`, on the same network as the computer. Restart Expo after changing its environment settings. `localhost` on the phone means the phone itself, and `0.0.0.0` is only a listening address. If needed, allow the backend through Windows Firewall on the private network. Keep `EXPO_PUBLIC_API_PREFIX` empty for this backend; routes have no automatic `/api/v1` prefix.

## Own routing server (optional)

Without it, routes come from the public OSRM server, which routes cars only. To run a Sri Lanka car and foot router on the backend computer (Docker Desktop needed), from `project/infra/osrm`:

```sh
./prepare.sh            # once; builds the map data
docker compose up -d    # car on localhost:5100, foot on localhost:5101
```

Add this to `.env` and restart the backend:

```dotenv
OSRM_REGIONS={"lk": {"drive": "http://localhost:5100", "walk": "http://localhost:5101"}}
```

Testing, Windows notes and troubleshooting: [own routing server guide](docs/own-routing-server.md).

## Production logging privacy

Run production Uvicorn with access logs disabled or with a reviewed privacy filter; for example, from project/ on Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host 0.0.0.0 --port 8000 --no-access-log
```

Do not use --reload in production. --no-access-log disables Uvicorn's access logger, which can otherwise record URLs/query strings; it does not disable the app's metadata-only request logs. Review every proxy, ingress/load balancer and monitoring/APM tool in front of the app for URL/query, header (especially Authorization) and request/response-body logging before deployment. Disable capture or filter before storage; merely hiding values in the dashboard is insufficient. Never put report text, transcripts, report language, coordinates or personal data in URLs. Reports route declarations allow only opaque ID path parameters and no query parameters; pagination transport requires a later agreed body-based design.

## Configuration

`.env.example` contains variable names only. Bare names have no assigned values and leave the settings defaults in effect when copied to `.env`. To override a setting locally, assign `NAME=value` in the ignored `.env` file or set an environment variable. NIC_HASH_PEPPER must be configured before startup outside explicit APP_ENV=test; Supabase credentials are required for authentication operations.

| Variable | Default / purpose |
| --- | --- |
| `APP_ENV` | `production`; header auth, its CORS header and `/docs` require an explicit `dev` value, which is refused beside a `SUPABASE_URL` that is not local |
| `APP_NAME` | `SafeStep`; reserved configuration field; API metadata currently retains its original title |
| `DEFAULT_COUNTRY` | `lk`; reserved default for future callers; stub request defaults currently use `lk` |
| `DEFAULT_LANGUAGE` | `en`; fallback used by `t(key, lang)` |
| `CORS_ORIGINS` | Comma-separated explicit origins, e.g. `http://localhost:5173,http://localhost:8081`; default `http://localhost:5173`. Legacy JSON lists also accepted. Wildcards rejected; credentials disabled. |
| `LOG_LEVEL` | `INFO` |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | Required for signup and profile access; secret stays backend-only |
| `SUPABASE_PUBLISHABLE_KEY` | Client/mobile key; not used for backend admin operations |
| `SIGNUP_RATE_LIMIT_PER_HOUR` | `5`; rolling-hour per-IP attempt limit shared in Postgres |
| `NIC_HASH_PEPPER` | Required outside explicit `APP_ENV=test`; at least 32 characters, backend-only, stable secret |
| `GROQ_API_KEY` | Backend-only Groq credential used by reporting preparation and post-submission analysis adapters; SecretStr, required when an adapter calls the provider; does not verify ZDR |
| `GROQ_TRANSLATION_MODEL` | `openai/gpt-oss-20b`, the existing documented model; project access/quality unverified |
| `GROQ_TRANSCRIPTION_TIMEOUT_SECONDS`, `GROQ_TRANSLATION_TIMEOUT_SECONDS` | `20` / `15`; bounded outer deadlines plus HTTP timeouts, no retries |
| `GROQ_REVIEW_AVG_LOGPROB`, `GROQ_REVIEW_NO_SPEECH_PROB` | `-0.5` / `0.6`; **unverified guesses** for segment review, not confidence |
| `REPORT_ANALYSIS_TOOLS_ENABLED` and the three `REPORT_TOOL_*_ENABLED` flags | All default `false`; legal and support tools are registered but disabled unless both master and per-tool flags are enabled. Legal matching uses a fixed 0.5 tag-match threshold; it is not an environment override. Similar-case is a separate teammate change and has no registered tool. |
| `REPORT_ANALYSIS_TOOL_MAX_STEPS`, `REPORT_ANALYSIS_DEADLINE_SECONDS` | Hard-capped at `3` steps and `90` seconds; used only when an enabled, registered tool is available. |
| `REPORT_OWNER_PEPPER` | Private owner HMAC secret, distinct from NIC pepper; at least 32 characters, no default, required outside explicit tests |
| `SUPABASE_KEY`, `DATABASE_URL` | Legacy/reserved settings, unused by authentication |
| `COUNTRIES_DIR` | `app/shared/countries`, resolved from the backend directory |
| `LOCALES_DIR` | `app/shared/locales`, resolved from the backend directory |
| `OSRM_REGIONS` | Empty; own routers per routing region and travel mode, as JSON (see above) |
| `OSRM_BASE_URL` | `https://router.project-osrm.org`; the shared router, car profile only |
| `PHOTON_BASE_URL` | `https://photon.komoot.io`; place search |
| `GEOAPIFY_API_KEY` | Optional backup place search, used only when Photon cannot be reached |
| `TRACKING_PAGE_BASE_URL` | Empty; public origin for journey links. Required outside `APP_ENV=dev\|test`; in dev, empty uses the request's origin |
| `ROUTE_ADVICE_LLM_ENABLED`, `ROUTE_AUDIT_LLM_ENABLED` | Both `false`; model-written route advice and the extra model audit, needing `GROQ_API_KEY` |
| `JOURNEY_STORE`, `HOTSPOT_SOURCE` | `auto`; in `APP_ENV=dev` or `test`, `memory` and `synthetic` keep journeys in memory and show demo areas even with Supabase set |

Other journey settings are listed in [journeys and hotspots](docs/journeys-and-hotspots.md#6-configuration).

Settings load `project/.env` independently of the working directory; environment values take precedence. Startup requires NIC_HASH_PEPPER and a different REPORT_OWNER_PEPPER outside explicit APP_ENV=test. Country and locale paths default to absolute package-relative paths. Explicit path overrides should use absolute paths for consistent startup from other directories. `.env` is ignored by Git; `.env.example` remains trackable.

## Folder map

```text
project/
  main.py              app factory, routers, background loops
  requirements.txt
  .env.example
  app/
    core/              settings, auth, jobs, logging
    modules/           auth, authority, emergency_contacts, hotspots, journeys,
                       legal_info, reports, sos, support_resources
    agents/            incident_analysis, integrity, route_risk, orchestrator
    db/migrations/     SQL, applied by hand
    shared/            schemas, country records, locales
  infra/osrm/          own routing server
  scripts/             data generation, imports, evaluation, checks
  docs/
  tests/
```

Generated caches and local virtual environments are omitted. Python namespace packages are used, so no `__init__.py` files are needed. Start Uvicorn and pytest from `project/`.

## Ownership and replacement handoff

Each owner implements behind shared schemas and service/agent signatures. Coordinate changes to shared contracts with D. Modules import their own service/schema files and shared/core contracts; they do not import other modules' internals. The orchestrator assembles service-layer tools.

| Person | Owns | Scope / remaining work |
| --- | --- | --- |
| A | `app/modules/journeys`, `app/modules/hotspots`, `app/agents/route_risk` | Place search, route options, exposure scoring, live journey lifecycle, share sessions/token lookup, hotspot grid/DBSCAN background job, and Route Risk output/prompt |
| B | `app/modules/sos`, `app/agents/integrity`, `app/db/migrations` | SOS event/dispatch integration, police directory lookup, SOS action logging, Integrity analysis/prompt, database migrations and access policies |
| C | `app/modules/authority`, `app/agents/orchestrator`, eval | Cases, actions, verified jurisdiction filtering, evidence-quality assessment, workflow tool inputs, durable trace integration, and evaluation scenarios |
| D | `app/core`, `app/modules/reports`, `app/agents/incident_analysis`, `app/shared` | Remaining report privacy gates, follow-up generation/answers, report-listing contract, mobile reporting integration, and agreed shared-contract evolution |

`app/agents/base.py` is a shared integration seam maintained by D. Its legacy ordinary-function registry is separate from the post-submission analysis tool registry in `app/agents/incident_analysis/tool_framework.py`, which registers the opt-in support-resource and legal-source lookups. C's eval responsibility currently maps to `tests/test_decision_rules.py` and workflow evaluation scenarios in the existing test files; legal retrieval has a separate labeled-case template and evaluator, currently unmeasured pending source IDs. B owns database migrations. `docs/reporting-tables.md` records requirements and alignment notes; migrations 004–011 contain the checked-in reporting/analysis SQL.

## API contracts

Use Swagger for complete Pydantic request and response models. Report intake, consent, follow-ups, SOS triggers, and authority actions require `country` and `region`. Journey requests default to `lk` / `lk`; filterable GET endpoints expose country/region query parameters.

| Area | Endpoints |
| --- | --- |
| Core | `GET /`, `GET /health`, `GET /config/country/{code}` |
| Journeys (live) | `GET /journeys/config`, `POST /journeys/search-places`, `POST /journeys/routes`, `GET /journeys/routes/{case_id}/advice`, `POST /journeys/start`, `POST /journeys/{id}/location`, `POST /journeys/{id}/arrival`, `POST /journeys/{id}/stop` |
| Sharing (live) | `POST /share-sessions`, `POST /share-sessions/{id}/stop`, `GET /track/{token}`, tracking page `GET /t/{token}` (HTML, not in the schema) |
| SOS | `GET /sos/call-target/{contact_id}` (live), `/emergency-location-shares` (live, below); stubs: `POST /sos/trigger`, `GET /sos/nearby-police`, `GET /sos/emergency-numbers` |
| Auth and contacts (live) | `POST /auth/signup`, `GET /auth/me`, `GET /emergency-contacts`, `POST /emergency-contacts`, `PATCH /emergency-contacts/{id}`, `DELETE /emergency-contacts/{id}`, `POST /emergency-contacts/{id}/primary` |
| Reports (live) | `POST /reports/transcribe`, `POST /reports/prepare`, `POST /reports`, `POST /reports/history`, `GET /reports/{report_id}`, `DELETE /reports/{report_id}`, `GET /reports/{report_id}/guidance`, `POST /reports/{report_id}/withdraw`, `PATCH /reports/{report_id}/consent`, `POST /reports/{report_id}/details`, `GET /health/support-resources` |
| Reports (legacy stubs) | `POST /reports/{id}/followup`, `POST /reports/{id}/consent` |
| Hotspots (live) | `GET /hotspots` |
| Authority | `GET /authority/cases`, `GET /authority/cases/{id}`, `POST /authority/cases/{id}/actions`, `GET /authority/hotspots`, `GET /authority/actions`, `GET /authority/all/cases`, `GET /authority/all/hotspots` |

### SOS emergency-contact calls

`GET /sos/call-target/{contact_id}` requires a valid Supabase bearer session.
It reads the selected contact from `emergency_contacts` using the user's token,
RLS, and an explicit owner filter, and returns `{contact_id, name, phone}` with
`Cache-Control: no-store`. Missing or unowned contacts return 404; unavailable
storage returns a sanitized 503. No arbitrary phone number or location is accepted.

The existing Home and SOS Call buttons resolve this target, then open the
device's `tel:` handler. The phone controls confirmation and call placement;
the backend does not place calls or claim anyone was alerted. This follows
SafeStep's saved-contact/device-dialer behavior, with a fresh owner-checked
lookup before opening the dialer. Leaving the screen or changing accounts
cancels a pending call lookup. The existing manual-dial message handles failures.

Use frontend API mode and the same Supabase project as the contact feature.
Migration `006_emergency_contacts.sql` must already be applied; no additional migration or call provider
is needed. To test on a phone: sign in, save a contact, open SOS, select a contact,
and press Call. Verify the phone shows the saved number. Opening SOS alone must
not open the dialer or request location. The other SOS endpoints listed above
retain their placeholder behavior. SMS location sharing is described below.

### Editing and removing contacts

Apply `app/db/migrations/019_manage_emergency_contacts.sql` once in the Supabase
SQL editor, after 006. Until then these three actions return 503; listing and
adding keep working.

| Endpoint | Behavior (Bearer session, own contacts only) |
| --- | --- |
| `PATCH /emergency-contacts/{id}` | Replaces name, phone and relationship; returns the contact |
| `DELETE /emergency-contacts/{id}` | Removes it (204); removing the primary contact promotes the next one |
| `POST /emergency-contacts/{id}/primary` | Swaps it with the current primary contact (204) |

A missing or another user's contact returns 404. Users have no direct update or
delete permission on the table; the migration's functions make each change.

### SMS location sharing

Apply `app/db/migrations/007_emergency_location_shares.sql` once in the Supabase
SQL editor. It creates a private latest-position table and bounded RPC functions.
No new credentials, SMS provider, or process-local store is needed.

| Endpoint | Access and behavior |
| --- | --- |
| `POST /emergency-location-shares` | Bearer session; `{position: {latitude, longitude}, accuracy_m}` creates/reuses the caller's 30-minute link (201) |
| `PATCH /emergency-location-shares/{share_id}` | Bearer session; owner replaces the last fix without extending expiry |
| `DELETE /emergency-location-shares/{share_id}` | Bearer session; owner revokes the link (204) |
| `GET /emergency-location-shares/{share_id}` | Public capability read; latest fix, accuracy, updated time and expiry only |
| `GET /track/emergency/{share_id}` | Public recipient page; polls every five seconds and labels updates older than 30 seconds as paused |

Start/read/update responses match the existing mobile adapter:
`{share_id, position, accuracy_m, updated_at, expires_at}`. Share IDs contain 32
random bytes encoded as 43 URL-safe characters, never JWTs or user IDs. Anyone
holding or receiving a forwarded link can read it until expiry/revocation. RLS
and RPC ownership checks protect writes; public reads use only the publishable
key. Responses disable caching and referrers; Uvicorn access logs redact these
tracking tokens. Configure equivalent redaction for any deployment proxy logs.

Each user has one active link, with a fixed 30-minute deadline and no stored
history. New starts reuse an active token and overwrite the latest fix. Expired
rows are purged on start; the migration README includes a periodic cleanup query
for physical retention when there are no new starts. The store is shared across
backend workers and survives restarts.

On the phone, **SOS → Send location** asks for foreground location permission,
uploads the first fix, and opens an SMS draft for the selected saved contact.
The user reviews it and presses Send in Messages. No SMS is sent by the server,
and opening a draft is not proof of delivery. Returning to the SOS screen keeps
uploading fixes at most once every ten seconds. Backgrounding/locking the app
pauses updates; Stop sharing revokes the link. Leaving the screen attempts
revocation and always stops local GPS watching. If that request fails, the last
fix may remain readable until the fixed expiry.

Set frontend API mode and a device-reachable backend URL. SMS links use that URL
unless `EXPO_PUBLIC_APP_URL` supplies a public origin serving this same backend.
The recipient page is included here; no separate web frontend is required.
LAN links work only on the same reachable network. Contacts outside the LAN
need a public HTTPS backend address. The map uses OpenStreetMap and shows the
last received position and the reported GPS accuracy, not a guaranteed current
position. Existing call behavior and mobile layout are unchanged.

Verification: `python -m pytest tests/test_emergency_location_shares.py` mocks
Supabase HTTP. `scripts/test_emergency_location_shares.mjs` executes migration
007 in an isolated in-memory PostgreSQL engine; it never connects to Supabase.
Install `@electric-sql/pglite` separately for that script or set `PGLITE_MODULE`
to its absolute `dist/index.js` path. No actual SMS is sent by automated tests.

Route input uses `from` and `to` coordinate objects and `mode: "walk"` or `"drive"`. Output fields include `time_minutes`, `distance_km`, `exposure_count`, `recommended`, and `reasoning`, plus geometry, reason codes and a background advice ticket. Tracking returns 404 for unknown, expired or stopped tokens and exposes a position only while the traveller is sharing; see [docs/journeys-and-hotspots.md](docs/journeys-and-hotspots.md). SOS trigger does not send alerts or dispatch anyone. Emergency numbers come from country configuration; police `119` is the explicitly required Sri Lanka configuration value.

### Authority console API

Every authority endpoint requires an `officer` access token. For explicit `APP_ENV=dev` only, `X-Dev-Role: officer` supplies a fictional principal. Invalid/missing tokens return 401; wrong roles return 403. Scope comes from the officer's `officer_jurisdictions` rows inside every SQL function, never from the request; an officer with none gets 403. Their own regions are the default; `/authority/all/cases` and `/authority/all/hotspots` give a read-only view of every region of their country, where decisions are refused and reporter identity is never shown. List routes take only `limit` and `cursor`. Recording an action needs `{decision, reason}` and an `Idempotency-Key` header; reasons are mandatory, non-blank and have phone numbers, emails and ID numbers masked before storage. Officers see the AI analysis (English summary, incident type, severity, red flags), never report text, and reporter name/email only under current consent.

The console reads what the mobile reporting flow already produces: cases are the `report_cases` rows the incident-analysis worker opens (migrations 006/007), with their `report_analyses`; officer decisions move `report_cases.state`; hotspot areas come from the hotspots module through `app.state.hotspot_source`, so officers see the same areas as travellers. [`015_authority_console.sql`](app/db/migrations/015_authority_console.sql), a **draft awaiting B's review**, adds only officer jurisdictions, the append-only action log and the functions; until it is applied the routes return 503. Full contract, setup SQL for officer jurisdictions, verification and open questions: [docs/authority-api.md](docs/authority-api.md).

## Traveller authentication setup

1. Coordinate with B and apply `app/db/migrations/001_profiles.sql`, then `002_nic_registry.sql` in Supabase. They create profiles/RLS, the service-role-only rolling-hour rate limiter and the private keyed-hash registry.
2. Keep public Supabase signup disabled. Set `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `NIC_HASH_PEPPER` (securely generated, at least 32 characters), and optionally `SIGNUP_RATE_LIMIT_PER_HOUR` in the ignored `.env`. Startup fails without a valid pepper except in explicit `APP_ENV=test`; there is no default pepper. Set `APP_ENV=production` for real-token testing. Use asymmetric JWT signing keys (ES256 or RS256); legacy HS256 is intentionally unsupported pending an explicit setting.
3. Call `POST /auth/signup` (from `/docs` in `APP_ENV=dev` with a local Supabase, otherwise with any HTTP client) with fictional test details: email `traveller@example.com`, password/confirmation `Fictional123`, invented NIC `955501234V`, and optionally name `Fictional Traveller`. Success is 201 with id and email only; duplicate email is 409 `email already registered`. Routes have no `/api/v1` prefix.
4. Log in from the mobile app using Supabase `signInWithPassword` and the publishable key, then authorize Swagger with the returned access token. Call `GET /auth/me` to retrieve id, email, role and country.

NIC format eligibility does not prove identity. Raw/canonical NIC is discarded; retain only verification status/timestamp and an HMAC-SHA256 hex digest in private nic_registry for duplicate prevention. Remove spaces, uppercase, then convert old `YY DDD SSS C + V/X` to `19 + YY + DDD + 0 + SSS + C`; the approved fictional pair `955501234V` and `199555001234` hashes identically with the same pepper. The primary key on nic_hash prevents concurrent duplicates. Duplicate NIC attempts receive generic 409 `We could not create an account with these details. If you already have an account, please log in.`

The registry has no public API or client access and must never be joined to reports, cases, hotspots or data an officer/admin can query. Request bodies and validation inputs must never be logged or traced. All signup validation failures use the same generic response. Clients cannot choose a role; signup always creates a traveller in app_metadata. Officer/admin provisioning must also insert a profile. Multiple NICs or another woman's NIC can bypass this eligibility check. The pepper cannot be rotated without invalidating existing hashes; existing accounts cannot be backfilled from NICs that were previously discarded.

Signup accepts optional `name`: trim surrounding whitespace; omitted, null, empty and whitespace-only values are absent. A nonempty name must contain 1–60 characters after trimming. The backend stores it only as `user_metadata.display_name`; it is never a role or app_metadata field and never appears in the signup response. Passwords must match, contain letters and numbers, and be 8–72 characters with at most 72 UTF-8 bytes. No truncation is performed. Invalid name/password returns the existing generic 422 message. Supabase's [official Auth source](https://github.com/supabase/auth/blob/master/internal/api/password.go) sets a 72 limit and checks byte length; multibyte passwords may reach it before 72 characters.

For browser clients, set `CORS_ORIGINS` in the ignored `.env` to comma-separated origins such as `http://localhost:5173,http://localhost:8081`. Authorization and Content-Type headers are allowed; credentialed CORS is disabled and wildcard origins are rejected. `.env.example` contains the variable name only. Changing this setting does not add an API path prefix.

Login, refresh, persistent session storage and logout belong to the mobile client and Supabase. Enable client persistent storage/automatic refresh and leave Supabase session time-box/inactivity limits disabled for sessions that persist until logout. The backend adds no session limit and verifies each access token's normal expiry. Configure trusted proxy handling at deployment for accurate client IP rate limiting; untrusted forwarded headers are ignored by the application.

Signup creates the auth user, inserts the private hash registry row, then inserts profiles. Registry/profile insert failures trigger registry deletion by the new user's id followed by auth-user deletion (which also cascades); cleanup retries transient failures. A failed deletion emits the fixed event `signup_compensation_failed` and requires operational reconciliation. Upstream exception details are never logged, returned or chained into signup errors. Auth creation and PostgREST inserts are separate operations: provider outages, process termination and ambiguous auth-create timeouts cannot be made fully atomic by this compensation. No live Supabase calls are required by the tests.

B/operations should periodically purge inactive rate-limit buckets using the SQL comment in the migration. Each active IP bucket retains at most the configured number of attempts; cleanup runs separately from signup transactions.

## Agent and job interfaces

The legacy `Agent.run(case_record: CaseRecord) -> AgentMessage` implementations return fixed, labelled stub data and do not call an LLM. The live report-analysis worker is a separate path in `app/agents/incident_analysis/job.py`; it calls Groq adapters, validates analyst/reviewer outputs, and persists only through report-analysis repository methods. The generic orchestrator still validates case/scope and sender ownership, applies only the sender-owned section, and uses in-memory graph state. Do not treat its content-bearing trace scaffold as suitable for report narratives.

The legacy LangGraph report flow is not the live reporting path. Current report flow: create commits the report, then a newly created report (201, not replay) schedules a best-effort reference-only `report_analysis` job. That job runs analyst -> reviewer -> optional one revision/re-review -> deterministic escalation. Integrity analysis and follow-up generation are not connected to this job.

Route graph: `routes + scores -> Route Risk draft -> Integrity audit -> revise once if rejected -> reaudit -> fixed template if still rejected`. Code also rejects advice containing the word `safe` or lacking `lowest reported exposure`, even if Integrity approves it. The fallback is built from tool output and stored in the orchestrator-owned `final_route_advice` field.

`enqueue_job(name, payload, background_tasks)` in `app/core/db.py` schedules the reference-only report-analysis worker through FastAPI `BackgroundTasks`. Its payload contains report ID, country, and region only. Jobs are best effort, have no durable delivery, and can be lost on shutdown. The worker constructs Groq adapters and does not run inside the create request. Other graph builders are not invoked by current API handlers.

The tool registry in `app/agents/base.py` assembles ordinary functions from the module services:

| Tool | Current behavior |
| --- | --- |
| `redact(text)` | Pure identifier regex/English digit-word tool: RedactionResult.text plus type/count-only replacement summaries; names/addresses remain unimplemented, so this is not full privacy clearance |
| `GroqTranscriber.transcribe(...)` | Used by report transcription; validates PCM, wraps WAV in memory, calls Groq Whisper; transient text/segments, safe fixed errors; tests mock HTTP |
| `GroqTranslator.translate(...)` | Used by report preparation; fixed faithful-translation prompt, stored language, English target, no tools; rejects placeholder-count corruption; tests mock HTTP |
| Groq incident analyst/reviewer/reviser | Used by the post-submission analysis job; fixed prompts, strict schemas, bounded individual calls; tests mock HTTP |
| `coarsen(lat, lng)` | Pure spherical-bands-v1 grid: nominal 1 km bands/cells, four-decimal centres, strict manual input checks and fixed errors without values; see contract section 18 |
| `cluster_hotspots(points, min_reports=3)` | Rejects thresholds below three, hides inputs below the threshold, otherwise returns a fictional aggregate; no spatial clustering |
| `score_route_exposure(route, hotspots)` | Returns a fixed labelled zero score; no exposure calculation |

This legacy registry does not register incident-analysis lookup tools. The latter
uses the strict opt-in framework described above; only
`lookup_support_resources` is registered, and its flags default off.

## Country extension and localisation

Add a two-letter lowercase JSON filename in `app/shared/countries/`, using the validated fields in `lk.json`: code/name, default and enabled languages, emergency numbers, map bounds/centre/zoom, routing region, and travel modes. Add matching locale JSON files for any new enabled languages. No country registry or Python changes are required to load the new record or serve `GET /config/country/{code}`. Country codes are case-normalised; missing/invalid codes return 404 at the endpoint.

All locale files must contain the same flat string keys and template parameters. `si` and `ta` use visible `TODO_TRANSLATE` placeholders, allowed by tests. `t(key, lang)` tries the requested locale, then the configured application default language, then the key itself. Callers should explicitly pass the country's `default_language` when no traveller preference exists; Sri Lanka defaults to `si`, while application fallback defaults to `en`.

## Privacy and persistence boundaries

Domain reporting tables carry `country` and `region`. The live `reports` row contains neither user_id nor owner_hash; private ownership and consented identity use separate tables. Migrations 004–011 define the checked-in reporting/analysis schema, including the unlinkable tool-audit table and curated support/legal source tables. These curated corpora contain no report-derived data and are readable by the service role only; the application role has SELECT only. Raw NIC numbers must never be stored; retain only verification status/timestamp and a keyed hash in the private auth-only registry, never linked to reports. Report text is persisted only after server-side redaction and English translation; redaction is imperfect and provider ZDR remains unverified. Logs are intended to contain metadata rather than bodies, tracking tokens, or identities; verify independent deployment logging separately.

## Phase 1 versus later scaling

| Concern | Phase 1 scaffold | Later implementation |
| --- | --- | --- |
| API | One stateless modular FastAPI app, fixed responses | Replicate the same app behind a load balancer; preserve module boundaries |
| Background work | Non-durable `BackgroundTasks` placeholder | Durable queue and independently scalable workers behind `enqueue_job` |
| Database | Supabase admin client, auth migrations, and reporting migrations 004–011 are present in the repository | Verify deployed migration state, audit retention, curated resource/legal-source ownership, external retention, and spatial consumers |
| Geographic scope | `country`/`region` record fields and JSON country configs | Data residency and partition strategy by country/region; add configs without a code registry |
| Auth/jurisdiction | Supabase signup, verified JWT roles, profile lookup; dev header only in dev; officer (country, region) jurisdictions in draft migration 015 | Apply B's migrations and verify project settings; an agency model and admin provisioning process are still to agree |
| Agents | Fixed outputs, bounded LangGraph paths, local traces | Inject model clients in workers, persist traces and evaluate outputs; retain code-enforced rules |
| Geospatial tools | Real routing (OSRM), exposure scoring, DBSCAN clustering and ~1 km coarsening in the modules | A hosted router with the backend; traffic is not modelled |
| Localisation | English plus marked Sinhala/Tamil placeholders | Reviewed translations with continued key/template parity checks |

## Tests and verification

From `project/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

On macOS/Linux use `.venv/bin/python -m pytest -q`.

Historical scaffold Step 6 verification: **105 passed**, with four dependency warnings (Starlette/AnyIO deprecation, a LangGraph serializer default warning, and two Pydantic/FastAPI alias metadata warnings). Tests confirm the `from`/`to` input aliases and generated schema work despite those warnings. All direct dependency pins were checked and Supabase, NumPy, and scikit-learn imports succeeded. A live Uvicorn server returned 200 for `/health` and `/docs`, then shut down cleanly.

The tests cover endpoint contracts, NIC format eligibility, signup validation/privacy/compensation, signed JWT verification, dev-only auth, required action reasons, reference-only deferred jobs, stateless placeholders, country extension, locale parity/fallback, agent ownership/isolation, trace append behavior, the three-report threshold, the fixed coarsening interface, all 32 rule combinations, actual parallel graph execution, one-revision limits, and route-template fallback. Supabase is mocked; migration execution and real project settings require separate integration verification.


## Implemented reporting subset and remaining gates

Read the [reporting API/privacy contract](docs/reporting-contract.md), [database requirements and migration alignment](docs/reporting-tables.md), and [mobile implementation plan](../frontend/docs/reporting-contract-mobile.md). The core report routes and post-submission analysis job are live in this backend; legacy follow-up routes remain stubs. The mobile app does not yet expose all backend capabilities. **Known code gap:** prepare currently performs text/provider work before coarsening its retained transient location, contrary to the required immediate-coarsening order; the raw coordinates are not sent as model arguments, but this needs a separate code fix. Keep fictional test fixtures and verify deployment/provider privacy settings before processing real data.

The generic analysis-tool protocol, registered support-resource and legal-source
lookups, opt-in worker integration, and migration-008 audit writer are implemented
and covered by mocked tests. All flags default off, so normal analysis behavior is
unchanged. Production curation and deployment are unverified. The configured demo
database returned two active support rows and one demo-marked English legal source
in a read-only query; support rows lack explicit demo metadata and must not be
assumed demo-only or production-verified. Migrations 009–010 and TODO
templates/import/evaluation scripts are checked in, but deployment, resource-curator
ownership and qualified legal-review ownership remain unverified/open. Emergency
lookups are deterministic; missing verified contacts report `not_configured` in
logs and `/health/support-resources`. `GET /reports/{report_id}/guidance` returns
localized support cards and legal passages from persisted verified IDs, with
configurable limits and a distinct `lookup_failed` status. The legal evaluation
template has no expected source IDs yet and reports `not_measured`; no retrieval
score is claimed. Similar-case lookup is being built separately by a teammate. See [analysis-tools-design.md](docs/analysis-tools-design.md),
[support-resources-verification.md](docs/support-resources-verification.md), and
[legal-corpus.md](docs/legal-corpus.md).

- **Provider:** sole Phase 1 provider is Groq. Speech is Groq Whisper whisper-large-v3 via audio transcription (verbose_json segments), followed by edit/confirm. Faithful English translation uses the existing Groq-hosted language model on confirmed, regex-redacted text. No summarizing/softening, altered placeholders or stronger certainty; preserve hedges. No fallback provider or audio-to-English shortcut.
- **ZDR gate:** the project owner must confirm Groq organization/feature Zero Data Retention for transcription and text inference before real voice/model-bound text. Until confirmed, fictional voices and already-redacted fictional model text only. GROQ_API_KEY is not confirmation. Sinhala/Tamil, romanised/mixed language accuracy and translation quality remain unverified; edit/confirm and source/English comparison mitigate, not eliminate, errors. Segment avg_logprob/no_speech_prob flags are unverified heuristics, not confidence percentages.
- **Audio:** capture PCM in phone memory, at most 55 seconds and 10,000,000 bytes; upload once, backend wraps WAV in memory. No disk files, spooling, audio logs, cache, queue or retries. The native capture/Expo Go capability is still unverified; do not substitute file recording. The only raw transcript response is transient to its authenticated owner.
- **Prepare:** traveller auth; immediately coarsen transient coordinates to approximately 1 km inside ingress, then confirmed text -> regex redact -> language classify -> translate. Synchronous approximately 30-second deadline; direct timeout/try-again error, no background prepare job/polling. Incident Analysis owns the narrow classifier tool; only Latin script may use one 5-second fixed-prompt/no-tools/no-retry call, and error/timeout returns unknown/detected without blocking. Full agents remain background-only.
- **Language/time:** text sends no language/language_hint; voice sends a changeable si/ta/en default independent of stored report language. Store si/ta/en/si_en/ta_en/unknown and detected/user provenance. Approximate period plus optional date/clock/timezone preserves precision, including date alone. Shared timezone checks stay syntax-only; future code must validate against country config, as it must for district/scope data.
- **Storage:** only redacted source and English on the server, never unredacted text, audio or raw coordinates. Reports have no account ID/hash. Private report_owners holds only the report association and HMAC owner_hash using REPORT_OWNER_PEPPER; never join it into officer queries/agents/maps or link NIC registry to reports. Reporter identities resolve current name/email only through a separate current-consent vault row; revocation deletes it, and every versioned choice/locale/time is recorded. Reporting/private tables are backend-only with RLS and explicit denied client access; a service client still needs ownership/jurisdiction checks.
- **Review/create/lifecycle:** show redacted source beside English labelled Machine translated. Subject is me/someone_else; consent defaults anonymous. Create returns 201 only after atomic one-time preparation consumption, owner/consent writes and idempotency outcome. Used/expired/superseded preparation content is deleted; content-free bindings prevent duplicate creates. Post-submit tap details and two skippable follow-up rounds are immutable additions. Withdraw/delete exclude evidence immediately, hide stale hotspot output and recompute the three-report minimum; late workers cannot restore it.
- **Device drafts:** current drafts are memory-only; planned offline drafts may contain her own unredacted text only encrypted and account-bound, no audio/raw coordinates/backup/sync. Clear on successful submit, logout and Start over, with explicit handling of uncertain write keys. Anyone with access to an unlocked signed-in phone could read a draft; encryption at rest does not solve that limitation.
- **Mandatory error gate:** before enabling prepare/create/additions, implement an app-wide RequestValidationError handler returning only allowlisted field/type diagnostics and test real 422 responses/logs for text/coordinate leaks. Pydantic hide_input_in_errors does not remove structured input. No request/response bodies, error contexts/locals, report text or coordinates in logs/APM/traces.

The backend template lists GROQ_API_KEY and REPORT_OWNER_PEPPER as **names only**. No Google Cloud speech/translation variables or credential-file paths are needed. Groq settings/adapters, REPORT_OWNER_PEPPER startup checks, reporting transactions/routes, and the safe validation handler are implemented. Native recording, external retention/purge, ZDR verification, account deletion, and pepper rotation still need review. No secret or live setting is changed by documentation alignment. Never put either variable in frontend configuration.

The Build Step/Task paragraphs below are historical implementation snapshots. Their
"not yet implemented" statements describe the state at that step; use the live
status and route tables above, plus reporting-contract section 26, for current state.

Documentation-step verification: the unchanged backend suite passed **308 tests, 6 warnings** after Step 3; reporting schema tests validate all seven fictional JSON examples. This does not verify provider settings, native recording, deployed tables or any of the planned endpoint controls. Subsequent execution results should be reported with their actual run.


Build Step 1 redaction now replaces supported phone/email/NIC shapes with per-type numbered placeholders at app/modules/reports/service.py; the existing graph adapter consumes result.text. No new reporting endpoints/provider calls are enabled. See [redaction coverage and limitations](docs/reporting-contract.md#17-build-step-1-regex-redaction-tool-and-known-limits). PERSON_n/name/address detection is **not implemented**; its strategy and the redaction-before-text-model boundary must be decided before prepare is enabled. Build Step 2 implements coarsening; the app-wide validation handler remains Build Step 3.


Build Step 2 adds pure get_district_centre(country, district_id) using optional CountryRecord.districts configuration. It never falls back to GPS or the country map centre. Build Step 4 subsequently adds sourced public lk district entries; missing IDs still fail closed. The spherical-bands-v1 coarsener returns only quantized centres; raw GPS does not enter value-bearing Pydantic exceptions. See [grid math, boundary conventions, accuracy limits and district lookup](docs/reporting-contract.md#18-build-step-2-fixed-report-privacy-grid-and-district-lookup). No handler integration, native capability or provider behavior is verified by this tool implementation.


Build Step 3 added the app-wide RequestValidationError handler with only declared field names and fixed error types, strict shared diagnostic models, and TestClient leak tests. Later route work added coverage for the live reporting endpoints. Signup's existing generic validation response remains unchanged. Report request logging is metadata-only in application middleware; independent server/proxy/client/APM logging is outside this test evidence. English spoken-digit normalization is implemented for the documented grammar; Sinhala/Tamil number-word phrases still need fluent review. See [contract evidence and release gates](docs/reporting-contract.md#19-build-step-3-validationprivacy-evidence-and-remaining-voice-gate).


Build Step 4 populates all 25 Sri Lankan public district reference points and existing en/si/ta labels in lk.json; get_district_centre reads them without a signature change. [Per-district sources, values and verification limits](docs/sri-lanka-district-centres.md) distinguish sourced GeoNames ADM2 reference points from unverified geometric centroids/official data. Sinhala/Tamil labels are flagged for native review. Route-introspection tests reject any declared report query parameter (including dependencies) or a non-ID path parameter. Country-config tests check exact frontend ID parity, all 25 centres within configured bounds and lookup compatibility. No frontend files, persistence, migrations or reporting routes are changed in this step.


Documentation clarification: prepared/stored reports use location_kind=district or coarse_point (null/absent only without location). District-only reports contribute solely to district-level totals; never map them as points, feed them to hotspot clustering/route exposure, or turn a configured administrative district reference point into a report location. Only eligible coarse_point reports supply spatial evidence and count toward the spatial three-report minimum. District reference points are administrative references, not incident locations; four-decimal representation does not imply accuracy. Manual map spot-checking is required before any district map display, and even reviewed references cannot be used as district-report incident points. Task 1 aligns shared schema discriminators; storage/consumer enforcement remains future work.

Authority owner C's pagination handoff: keep the complete no-query rule for reports routes. Authority list routes may optionally declare only limit (bounded page size) and cursor (opaque/non-sensitive). Require a registered-route inspection test, including dependencies, that fails on any other query parameter. Current authority stubs still declare country/region and need later alignment; this documents the requirement without changing routes/tests. Jurisdiction must come from verified authorization. See reporting contract section 21 and the table requirements.


Task 1 schema alignment: report outputs now use only coarse_point for the coarse location tag and require a matching server-owned location_kind when location exists. No-location outputs allow omitted/null kind. Updated tests/examples cover district/point/no-location and reject the obsolete tag; no routes or persistence are enabled. Authority country/region query parameters remain unchanged for C's later alignment.


Task 2 implements bounded English spoken-digit phone redaction in the existing pure redact tool: expanded 9/10-digit maximal runs, complete 94/0094 international forms, zero/oh/o, one-nine and double/triple, with whitespace/comma/hyphen grouping and um/uh/erm fillers. Complete spoken/numeric equivalents reuse PHONE_n; metadata contains type/count only. Short ordinary digit phrases survive. Sentence-split numbers, cardinal tens/hundreds, unsupported interruptions/mixed word-numeral forms and Sinhala/Tamil words remain limitations; long unrelated numeric-word sequences can be false positives. See reporting contract section 23 for exact rules and tested borderline results. No voice route, provider adapter, frontend, migration, persistence or dependency is added; Task 3 waits for approval.


Task 3 adds app/modules/reports/provider_tools.py behind async Transcriber/Translator interfaces. It reuses HTTPX (no new dependency), reads GROQ_API_KEY from settings, and defaults translation to the model already named by the frontend README/reporting contract: openai/gpt-oss-20b. Optional short vocabulary prompts are limited to 200 UTF-8 bytes; only approved non-personal vocabulary is permitted. Audio is mono 16-bit PCM, at most 55 seconds/10 MB, WAV-wrapped and uploaded in memory; no tempfiles, retries, redirects, logging of content or disk storage. Translation has a 15-second default deadline and preserves the exact placeholder multiset (including repeated labels), rejecting loss/duplication/invention. Fixed event/status/latency logs contain no provider exception/body. Threshold settings -0.5/0.6 are unverified review guesses. GROQ_* template additions are names only; no actual .env values are printed by task tooling, and no credentials/settings were changed in the ignored .env.

Official Groq documentation was checked for transcription/chat endpoints, parameters, response metadata, file/minimum-duration/prompt limits and ZDR. Read [provider notes, verification limits and test evidence](docs/reporting-contract.md#25-task-3-groq-speech-and-translation-adapters). Owner-confirmed organization/feature ZDR must cover both audio transcription and chat/text inference before real data; a key is not confirmation. Model permissions, si/ta/mixed-speech quality, faithful translation, native in-memory recording and operational privacy remain unverified. The adapters are now registered in the reporting preparation and post-submission analysis paths; tests mock provider HTTP and no live inference was performed.

The preceding redaction update also allows pure digit/repeat fragments across full stops/commas/question marks only if joined length is exactly 9/10 digits, and masks uninterrupted 12-digit spoken NIC shapes as ID_n. Spoken old NICs with V/X pronounced remain a gap (the numeric part may be phone-masked). Sinhala/Tamil number words remain unsupported. Routes, frontend, migrations and persistence are unchanged.

## Garbage incident type
garbage reports are auditable but do not create officer cases unless a red flag is present. The model's garbage label is honored only when the reporter's own text is plain noise, in any script (`looks_like_noise` in `app/agents/incident_analysis/job.py`; the translation is not used); otherwise the report is relabelled unknown and opens a standard-priority officer case (reason `reviewer_disagreement`), so report text cannot talk the model into dropping a report.
