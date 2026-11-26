# SafeStep Phase 1 backend

Owner D: backend setup and shared integration documentation. SafeStep is a safety platform for women travelling alone, starting in Sri Lanka. Traveller authentication uses Supabase Auth and profiles; the other feature modules remain working stubs. Reports, journeys, sharing, SOS events, and authority actions are fictional and never persisted. No model calls, routing requests or DBSCAN clustering run.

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

Open [health](http://127.0.0.1:8000/health), [Swagger docs](http://127.0.0.1:8000/docs), or [Sri Lanka config](http://127.0.0.1:8000/config/country/lk). The existing `/` greeting and `/health` status remain available. Health checks process liveness only and do not test external dependencies.

These links work on the backend computer. A physical phone must use `http://<computer-LAN-IP>:8000` as `EXPO_PUBLIC_API_BASE_URL` in `frontend/.env`, on the same network as the computer. Restart Expo after changing its environment settings. `localhost` on the phone means the phone itself, and `0.0.0.0` is only a listening address. If needed, allow the backend through Windows Firewall on the private network. Keep `EXPO_PUBLIC_API_PREFIX` empty for this backend; routes have no automatic `/api/v1` prefix.

## Configuration

`.env.example` contains variable names only. Bare names have no assigned values and leave the settings defaults in effect when copied to `.env`. To override a setting locally, assign `NAME=value` in the ignored `.env` file or set an environment variable. NIC_HASH_PEPPER must be configured before startup outside explicit APP_ENV=test; Supabase credentials are required for authentication operations.

| Variable | Default / purpose |
| --- | --- |
| `APP_ENV` | `production`; header auth requires an explicit `dev` value |
| `APP_NAME` | `SafeStep`; reserved configuration field; API metadata currently retains its original title |
| `DEFAULT_COUNTRY` | `lk`; reserved default for future callers; stub request defaults currently use `lk` |
| `DEFAULT_LANGUAGE` | `en`; fallback used by `t(key, lang)` |
| `CORS_ORIGINS` | Comma-separated explicit origins, e.g. `http://localhost:5173,http://localhost:8081`; default `http://localhost:5173`. Legacy JSON lists also accepted. Wildcards rejected; credentials disabled. |
| `LOG_LEVEL` | `INFO` |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | Required for signup and profile access; secret stays backend-only |
| `SUPABASE_PUBLISHABLE_KEY` | Client/mobile key; not used for backend admin operations |
| `SIGNUP_RATE_LIMIT_PER_HOUR` | `5`; rolling-hour per-IP attempt limit shared in Postgres |
| `NIC_HASH_PEPPER` | Required outside explicit `APP_ENV=test`; at least 32 characters, backend-only, stable secret |
| `SUPABASE_KEY`, `DATABASE_URL` | Legacy/reserved settings, unused by authentication |
| `COUNTRIES_DIR` | `app/shared/countries`, resolved from the backend directory |
| `LOCALES_DIR` | `app/shared/locales`, resolved from the backend directory |

Settings load `project/.env` independently of the working directory; environment values take precedence. Startup requires NIC_HASH_PEPPER outside explicit APP_ENV=test, including when running feature stubs. Country and locale paths default to absolute package-relative paths. Explicit path overrides should use absolute paths for consistent startup from other directories. `.env` is ignored by Git; `.env.example` remains trackable.

## Folder map

```text
project/
  main.py
  requirements.txt
  .env.example
  README.md
  app/
    core/
      config.py
      db.py
      auth.py
      countries.py
      i18n.py
      logging.py
    modules/
      journeys/
        router.py
        service.py
        schemas.py
      hotspots/
        router.py
        service.py
        schemas.py
      sos/
        router.py
        service.py
        schemas.py
      reports/
        router.py
        service.py
        schemas.py
      authority/
        router.py
        service.py
        schemas.py
    agents/
      base.py
      incident_analysis/
        agent.py
        prompts.py
      integrity/
        agent.py
        prompts.py
      route_risk/
        agent.py
        prompts.py
      orchestrator/
        graphs.py
        rules.py
        trace.py
    db/
      migrations/
        README.md
    shared/
      schemas/
        case_record.py
        agent_message.py
        trace_entry.py
        common.py
      countries/
        lk.json
      locales/
        en.json
        si.json
        ta.json
  tests/
    test_health.py
    test_country_config.py
    test_locales_parity.py
    test_agent_interface.py
    test_decision_rules.py
```

Generated caches and local virtual environments are omitted. Python namespace packages are used, so no `__init__.py` files are needed. Start Uvicorn and pytest from `project/`.

## Ownership and replacement handoff

Each owner can implement behind the existing schemas and service/agent signatures. Coordinate changes to shared contracts with D. Modules import their own service/schema files and shared/core contracts; they do not import other modules' internals. The orchestrator assembles service-layer tools.

| Person | Owns | Stubs to replace later |
| --- | --- | --- |
| A | `app/modules/journeys`, `app/modules/hotspots`, `app/agents/route_risk` | Place search, route options, exposure scoring, live journey lifecycle, share sessions/token lookup, hotspot grid/DBSCAN background job, and Route Risk output/prompt |
| B | `app/modules/sos`, `app/agents/integrity`, `app/db/migrations` | SOS event/dispatch integration, police directory lookup, SOS action logging, Integrity analysis/prompt, database migrations and access policies |
| C | `app/modules/authority`, `app/agents/orchestrator`, eval | Cases, actions, verified jurisdiction filtering, evidence-quality assessment, workflow tool inputs, durable trace integration, and evaluation scenarios |
| D | `app/core`, `app/modules/reports`, `app/agents/incident_analysis`, `app/shared` | Real auth, client factory/queue adapter, report intake/consent/follow-ups/voice handling, redaction and location coarsening, Incident Analysis output/prompt, locale translations and shared contract evolution |

`app/agents/base.py` is a shared integration seam maintained by D. C's eval responsibility currently maps to `tests/test_decision_rules.py` and workflow evaluation scenarios in the existing test files; no extra `eval/` folder was added. Migrations contain only B's ownership README.

## API contracts

Use Swagger for complete Pydantic request and response models. Report intake, consent, follow-ups, SOS triggers, and authority actions require `country` and `region`. Journey stub requests default to `lk` / `stub-region`; filterable GET endpoints expose country/region query parameters.

| Area | Endpoints |
| --- | --- |
| Core | `GET /`, `GET /health`, `GET /config/country/{code}` |
| Journeys | `POST /journeys/search-places`, `POST /journeys/routes`, `POST /journeys/start`, `POST /journeys/{id}/location`, `POST /journeys/{id}/stop` |
| Sharing | `POST /share-sessions`, `GET /track/{token}` |
| SOS | `GET /sos/call-target/{contact_id}`, `POST /sos/trigger`, `GET /sos/nearby-police`, `GET /sos/emergency-numbers` |
| Reports | `POST /reports`, `POST /reports/{id}/followup`, `POST /reports/{id}/consent` |
| Hotspots | `GET /hotspots` |
| Authority | `GET /authority/cases`, `GET /authority/cases/{id}`, `POST /authority/cases/{id}/actions`, `GET /authority/hotspots`, `GET /authority/actions` |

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
Migration 004 must already be applied; no additional migration or call provider
is needed. To test on a phone: sign in, save a contact, open SOS, select a contact,
and press Call. Verify the phone shows the saved number. Opening SOS alone must
not open the dialer or request location. SMS and location-sharing backend routes
are not implemented here; their existing frontend controls remain unchanged.
The other SOS endpoints listed above retain their placeholder behavior.

Route input uses `from` and `to` coordinate objects and `mode: "walk"` or `"drive"`. Output fields include `time_minutes`, `distance_km`, `exposure_count`, `recommended`, and `reasoning`. Zero exposure is fictional and conveys no measurement. Tracking returns a fixed placeholder even for unknown tokens; it never exposes a live location. SOS trigger does not send alerts or dispatch anyone. Emergency numbers come from country configuration; police `119` is the explicitly required Sri Lanka configuration value.

Every authority endpoint requires an `officer` access token. For explicit `APP_ENV=dev` only, `X-Dev-Role: officer` supplies a fictional principal. Invalid/missing tokens return 401; wrong roles return 403. The authority country/region query is a placeholder filter, not verified jurisdiction authorization. Action reasons are mandatory and cannot be blank.

## Traveller authentication setup

1. Coordinate with B and apply `app/db/migrations/001_profiles.sql`, then `002_nic_registry.sql` in Supabase. They create profiles/RLS, the service-role-only rolling-hour rate limiter and the private keyed-hash registry.
2. Keep public Supabase signup disabled. Set `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `NIC_HASH_PEPPER` (securely generated, at least 32 characters), and optionally `SIGNUP_RATE_LIMIT_PER_HOUR` in the ignored `.env`. Startup fails without a valid pepper except in explicit `APP_ENV=test`; there is no default pepper. Set `APP_ENV=production` for real-token testing. Use asymmetric JWT signing keys (ES256 or RS256); legacy HS256 is intentionally unsupported pending an explicit setting.
3. Open `/docs` and call `POST /auth/signup` with fictional test details: email `traveller@example.com`, password/confirmation `Fictional123`, invented NIC `955501234V`, and optionally name `Fictional Traveller`. Success is 201 with id and email only; duplicate email is 409 `email already registered`. Routes have no `/api/v1` prefix.
4. Log in from the mobile app using Supabase `signInWithPassword` and the publishable key, then authorize Swagger with the returned access token. Call `GET /auth/me` to retrieve id, email, role and country.

NIC format eligibility does not prove identity. Raw/canonical NIC is discarded; retain only verification status/timestamp and an HMAC-SHA256 hex digest in private nic_registry for duplicate prevention. Remove spaces, uppercase, then convert old `YY DDD SSS C + V/X` to `19 + YY + DDD + 0 + SSS + C`; the approved fictional pair `955501234V` and `199555001234` hashes identically with the same pepper. The primary key on nic_hash prevents concurrent duplicates. Duplicate NIC attempts receive generic 409 `We could not create an account with these details. If you already have an account, please log in.`

The registry has no public API or client access and must never be joined to reports, cases, hotspots or data an officer/admin can query. Request bodies and validation inputs must never be logged or traced. All signup validation failures use the same generic response. Clients cannot choose a role; signup always creates a traveller in app_metadata. Officer/admin provisioning must also insert a profile. Multiple NICs or another woman's NIC can bypass this eligibility check. The pepper cannot be rotated without invalidating existing hashes; existing accounts cannot be backfilled from NICs that were previously discarded.

Signup accepts optional `name`: trim surrounding whitespace; omitted, null, empty and whitespace-only values are absent. A nonempty name must contain 1–60 characters after trimming. The backend stores it only as `user_metadata.display_name`; it is never a role or app_metadata field and never appears in the signup response. Passwords must match, contain letters and numbers, and be 8–72 characters with at most 72 UTF-8 bytes. No truncation is performed. Invalid name/password returns the existing generic 422 message. Supabase's [official Auth source](https://github.com/supabase/auth/blob/master/internal/api/password.go) sets a 72 limit and checks byte length; multibyte passwords may reach it before 72 characters.

For browser clients, set `CORS_ORIGINS` in the ignored `.env` to comma-separated origins such as `http://localhost:5173,http://localhost:8081`. Authorization and Content-Type headers are allowed; credentialed CORS is disabled and wildcard origins are rejected. `.env.example` contains the variable name only. Changing this setting does not add an API path prefix.

Login, refresh, persistent session storage and logout belong to the mobile client and Supabase. Enable client persistent storage/automatic refresh and leave Supabase session time-box/inactivity limits disabled for sessions that persist until logout. The backend adds no session limit and verifies each access token's normal expiry. Configure trusted proxy handling at deployment for accurate client IP rate limiting; untrusted forwarded headers are ignored by the application.

Signup creates the auth user, inserts the private hash registry row, then inserts profiles. Registry/profile insert failures trigger registry deletion by the new user's id followed by auth-user deletion (which also cascades); cleanup retries transient failures. A failed deletion emits the fixed event `signup_compensation_failed` and requires operational reconciliation. Upstream exception details are never logged, returned or chained into signup errors. Auth creation and PostgREST inserts are separate operations: provider outages, process termination and ambiguous auth-create timeouts cannot be made fully atomic by this compensation. No live Supabase calls are required by the tests.

B/operations should periodically purge inactive rate-limit buckets using the SQL comment in the migration. Each active IP bucket retains at most the configured number of attempts; cleanup runs separately from signup transactions.

## Agent and job interfaces

`Agent.run(case_record: CaseRecord) -> AgentMessage` returns fixed, labelled stub data. Agents do not mutate their input or call an LLM. The orchestrator validates case/scope and sender ownership, applies only the sender-owned section, and appends dispatch/result trace entries with sender, receiver, content, timestamp, and latency. `CaseRecord` is JSON validated; per-invocation bookkeeping lives in the graph state. The graphs use no checkpointer and retain no state between runs.

Report graph: `redact -> [Incident Analysis || Integrity] -> evidence quality -> optional one reanalysis/reaudit -> decision rules`. High severity escalates; follow-up requests produce `ask_follow_up`; acceptance requires sufficient evidence, a passed integrity check, and known severity; otherwise the decision is `hold`. The current evidence-quality stub always remains insufficient, so its default path holds.

Route graph: `routes + scores -> Route Risk draft -> Integrity audit -> revise once if rejected -> reaudit -> fixed template if still rejected`. Code also rejects advice containing the word `safe` or lacking `lowest reported exposure`, even if Integrity approves it. The fallback is built from tool output and stored in the orchestrator-owned `final_route_advice` field.

`enqueue_job(name, payload, background_tasks)` in `app/core/db.py` schedules a reference-only placeholder through FastAPI `BackgroundTasks` after response delivery. Its worker currently validates the payload and logs a stub completion; it does **not** invoke either graph or store a result. Jobs are best effort, have no durable delivery, and can be lost on shutdown. Real workers can replace this seam later. Graph builders are invoked directly only in tests/background integration code, never by current API handlers.

The tool registry in `app/agents/base.py` assembles ordinary functions from the module services:

| Tool | Current behavior |
| --- | --- |
| `redact(text)` | Discards all text and returns a fixed placeholder |
| `coarsen(lat, lng)` | Validates coordinates, then returns one fixed fictional point; `LOCATION_GRID_KM=1.0` defines the future privacy target, not an implemented geographic transformation |
| `cluster_hotspots(points, min_reports=3)` | Rejects thresholds below three, hides inputs below the threshold, otherwise returns a fictional aggregate; no spatial clustering |
| `score_route_exposure(route, hotspots)` | Returns a fixed labelled zero score; no exposure calculation |

## Country extension and localisation

Add a two-letter lowercase JSON filename in `app/shared/countries/`, using the validated fields in `lk.json`: code/name, default and enabled languages, emergency numbers, map bounds/centre/zoom, routing region, and travel modes. Add matching locale JSON files for any new enabled languages. No country registry or Python changes are required to load the new record or serve `GET /config/country/{code}`. Country codes are case-normalised; missing/invalid codes return 404 at the endpoint.

All locale files must contain the same flat string keys and template parameters. `si` and `ta` use visible `TODO_TRANSLATE` placeholders, allowed by tests. `t(key, lang)` tries the requested locale, then the configured application default language, then the key itself. Callers should explicitly pass the country's `default_language` when no traveller preference exists; Sri Lanka defaults to `si`, while application fallback defaults to `en`.

## Privacy and persistence boundaries

All future domain tables must carry `country` and `region`; relevant record schemas already require them. Reports carry no reporter identity or identity references; identity belongs only in a separate vault that is not built here. Raw NIC numbers must never be stored; retain only verification status/timestamp and a keyed hash in the private auth-only registry, never linked to reports. Stub report text is not reflected or retained. Logs contain metadata rather than bodies, tracking tokens, or identities.

## Phase 1 versus later scaling

| Concern | Phase 1 scaffold | Later implementation |
| --- | --- | --- |
| API | One stateless modular FastAPI app, fixed responses | Replicate the same app behind a load balancer; preserve module boundaries |
| Background work | Non-durable `BackgroundTasks` placeholder | Durable queue and independently scalable workers behind `enqueue_job` |
| Database | Stub client descriptor; no connections, queries, or migrations | Supabase/Postgres client, migrations, geographic partitioning/indexes, access policies |
| Geographic scope | `country`/`region` record fields and JSON country configs | Data residency and partition strategy by country/region; add configs without a code registry |
| Auth/jurisdiction | Supabase signup, verified JWT roles, profile lookup; dev header only in dev | Apply B's migration and verify project settings; agency jurisdiction remains unimplemented |
| Agents | Fixed outputs, bounded LangGraph paths, local traces | Inject model clients in workers, persist traces and evaluate outputs; retain code-enforced rules |
| Geospatial tools | Fictional routes, grid cells, and scores | Real routing, deterministic scoring, clustering and ~1 km privacy coarsening behind current functions |
| Localisation | English plus marked Sinhala/Tamil placeholders | Reviewed translations with continued key/template parity checks |

## Tests and verification

From `project/`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

On macOS/Linux use `.venv/bin/python -m pytest -q`.

Step 6 verification: **105 passed**, with four dependency warnings (Starlette/AnyIO deprecation, a LangGraph serializer default warning, and two Pydantic/FastAPI alias metadata warnings). Tests confirm the `from`/`to` input aliases and generated schema work despite those warnings. All direct dependency pins were checked and Supabase, NumPy, and scikit-learn imports succeeded. A live Uvicorn server returned 200 for `/health` and `/docs`, then shut down cleanly.

The tests cover endpoint contracts, NIC format eligibility, signup validation/privacy/compensation, signed JWT verification, dev-only auth, required action reasons, reference-only deferred jobs, stateless placeholders, country extension, locale parity/fallback, agent ownership/isolation, trace append behavior, the three-report threshold, the fixed coarsening interface, all 32 rule combinations, actual parallel graph execution, one-revision limits, and route-template fallback. Supabase is mocked; migration execution and real project settings require separate integration verification.
