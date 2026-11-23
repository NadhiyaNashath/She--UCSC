# SafeStep Phase 1 backend

Owner D: backend setup and shared integration documentation. SafeStep is a safety platform for women travelling alone, starting in Sri Lanka. This backend is a modular FastAPI monolith containing interfaces and working stubs. Feature responses carry `stub: true`; reports, journeys, sharing, SOS events, and authority actions are fictional and never persisted. No model calls, routing requests, database queries, or DBSCAN clustering run.

## Run locally

Use Python 3.11 or later; verification used Python 3.12 on Windows. From the repository root, create a fresh environment using a working Python installation:

```powershell
cd project
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m uvicorn main:app --reload
```

If the `py` launcher is unavailable, substitute the executable path of your installed Python. The pre-existing `project/venv` points to an unavailable Python executable in the inspected workspace; it was left untouched. The commands above create a separate environment.

On macOS/Linux:

```bash
cd project
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
cp .env.example .env
.venv/bin/python -m uvicorn main:app --reload
```

Open [health](http://127.0.0.1:8000/health), [Swagger docs](http://127.0.0.1:8000/docs), or [Sri Lanka config](http://127.0.0.1:8000/config/country/lk). The existing `/` greeting and `/health` status remain available. Health checks process liveness only and do not test external dependencies.

## Configuration

`.env.example` contains variable names only. Bare names have no assigned values and leave the settings defaults in effect when copied to `.env`. To override a setting locally, assign `NAME=value` in the ignored `.env` file or set an environment variable. No credentials are needed to run the stubs.

| Variable | Default / purpose |
| --- | --- |
| `APP_ENV` | `dev`; header auth is available only for this exact value |
| `APP_NAME` | `SafeStep`; reserved configuration field; API metadata currently retains its original title |
| `DEFAULT_COUNTRY` | `lk`; reserved default for future callers; stub request defaults currently use `lk` |
| `DEFAULT_LANGUAGE` | `en`; fallback used by `t(key, lang)` |
| `CORS_ORIGINS` | JSON list, default `["http://localhost:5173"]` |
| `LOG_LEVEL` | `INFO` |
| `SUPABASE_URL`, `SUPABASE_KEY`, `DATABASE_URL` | Unset; reserved for a future client implementation |
| `COUNTRIES_DIR` | `app/shared/countries`, resolved from the backend directory |
| `LOCALES_DIR` | `app/shared/locales`, resolved from the backend directory |

Settings load `project/.env` independently of the working directory; environment values take precedence. Country and locale paths default to absolute package-relative paths. Explicit path overrides should use absolute paths for consistent startup from other directories. `.env` is ignored by Git; `.env.example` remains trackable.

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
| SOS | `POST /sos/trigger`, `GET /sos/nearby-police`, `GET /sos/emergency-numbers` |
| Reports | `POST /reports`, `POST /reports/{id}/followup`, `POST /reports/{id}/consent` |
| Hotspots | `GET /hotspots` |
| Authority | `GET /authority/cases`, `GET /authority/cases/{id}`, `POST /authority/cases/{id}/actions`, `GET /authority/hotspots`, `GET /authority/actions` |

Route input uses `from` and `to` coordinate objects and `mode: "walk"` or `"drive"`. Output fields include `time_minutes`, `distance_km`, `exposure_count`, `recommended`, and `reasoning`. Zero exposure is fictional and conveys no measurement. Tracking returns a fixed placeholder even for unknown tokens; it never exposes a live location. SOS trigger does not send alerts or dispatch anyone. Emergency numbers come from country configuration; police `119` is the explicitly required Sri Lanka configuration value.

Every authority endpoint requires `X-Dev-Role: authority` with `APP_ENV=dev`. Missing or invalid headers return 401; the `traveller` role returns 403. Any other environment rejects stub authentication with 401. Public stub endpoints remain available. The authority country/region query is a placeholder filter, not verified jurisdiction authorization. Action reasons are mandatory and cannot be blank.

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

All future domain tables must carry `country` and `region`; relevant record schemas already require them. Reports carry no reporter identity or identity references; identity belongs only in a separate vault that is not built here. NIC numbers must never be stored; verification retains only a verified flag and timestamp in that separate identity system. Stub report text is not reflected or retained. Logs contain metadata rather than bodies, tracking tokens, or identities.

## Phase 1 versus later scaling

| Concern | Phase 1 scaffold | Later implementation |
| --- | --- | --- |
| API | One stateless modular FastAPI app, fixed responses | Replicate the same app behind a load balancer; preserve module boundaries |
| Background work | Non-durable `BackgroundTasks` placeholder | Durable queue and independently scalable workers behind `enqueue_job` |
| Database | Stub client descriptor; no connections, queries, or migrations | Supabase/Postgres client, migrations, geographic partitioning/indexes, access policies |
| Geographic scope | `country`/`region` record fields and JSON country configs | Data residency and partition strategy by country/region; add configs without a code registry |
| Auth/jurisdiction | Dev header only; authority query filter | Verified identity/roles and server-enforced jurisdiction |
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

The five test files cover endpoint contracts, dev-only auth, required action reasons, reference-only deferred jobs, stateless placeholders, country extension, locale parity/fallback, agent ownership/isolation, trace append behavior, the three-report threshold, the fixed coarsening interface, all 32 rule combinations, actual parallel graph execution, one-revision limits, and route-template fallback. They do not validate real feature accuracy because those implementations are intentionally absent.
