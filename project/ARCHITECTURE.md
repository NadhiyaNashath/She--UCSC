# SafeStep backend architecture

This document is the shared context for everyone working in `project/`. Read it before writing code. It explains what the system is, how it is organised, who owns what, and the rules that must not be broken.

- **Status:** Phase 1 prototype. The structure, interfaces and stubs exist. Real features are being built on top of them.
- **Stack:** Python, FastAPI, LangGraph, Supabase (Postgres with PostGIS, Auth, row-level security), OSRM, Groq (open-weight LLMs and Whisper).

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
 |  modules/hotspots                                             |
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

The API modules and agents read and write Supabase directly. Journeys also calls OSRM. SOS calls the places source. Reports and Incident Analysis call Groq. Each module touches only the services it needs.

---

## 3. Design principles

1. **Modular monolith.** One FastAPI app, one deployment, independent modules. Modules talk only through defined interfaces, so any module can later become its own service without a rewrite.
2. **Stateless API.** Nothing is held in memory between requests. State lives in the database, so the API scales by adding instances.
3. **Agents never run inside a user request.** They run as background jobs through `enqueue_job(name, payload)`. Today that wraps FastAPI background tasks. Later it can wrap a real queue without changing callers.
4. **Deterministic work is plain code, not agents.** Redaction, location coarsening, DBSCAN clustering and route-exposure scoring are tool functions. Agents are used only where judgement is needed.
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
      auth.py                  get_current_user, require_role("traveller"|"authority")
      countries.py             loads country records, get_country(code)
      i18n.py                  t(key, lang), locale loading, fallback to default language
      logging.py               structured logging, request id
    modules/
      journeys/                places, routes, scoring, live journey, share sessions
      hotspots/                DBSCAN job, grid cells, 3-report minimum
      sos/                     SOS events, police lookup, actions log
      reports/                 intake, consent, follow-up questions, redaction, voice
      authority/               cases, hotspots, actions, jurisdiction filter
        (each module: router.py, service.py, schemas.py)
    agents/
      base.py                  Agent base class, LLM client interface, tool registry
      incident_analysis/       agent.py, prompts.py
      integrity/               agent.py, prompts.py
      route_risk/              agent.py, prompts.py
      orchestrator/            graphs.py, rules.py, trace.py
    db/
      migrations/              tables, RLS policies, identity vault
    shared/
      schemas/                 case_record.py, agent_message.py, trace_entry.py, common.py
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
| **D** | `core/`, `modules/reports`, `agents/incident_analysis`, `agents/base.py`, `shared/`, authentication (including the NIC check), redaction and Whisper, mobile app shell and reporting |

Changes to anything in `app/shared/` need agreement from all four owners, because every module depends on it. Open a short pull request, tag everyone, and avoid breaking changes.

---

## 6. Agents

### 6.1 Roles

| Agent | Owner | Judgement tasks | Tools |
|---|---|---|---|
| Incident Analysis | D | Interprets free text in any language, extracts location and time, classifies incident type, estimates severity, flags uncertainty, asks follow-up questions | Translation and normalisation helpers |
| Integrity and Anomaly | B | Detects identifying details, finds semantic duplicates across languages, assesses evidence quality, detects spam and manipulation, analyses patterns over time and place, audits route advice | Similarity and anomaly checks, location coarsening, area report-count lookup |
| Route Risk | A | Weighs time cost against reported exposure for the user's mode and situation, explains uncertainty, recommends an option | OSRM routing, route-exposure scorer, hotspot data |

**Deterministic tools (not agents):** speech-to-text (Whisper), regex redaction, location coarsening, text-similarity and anomaly checks, DBSCAN hotspot clustering (minimum 3 reports), OSRM route generation, route-exposure scorer.

### 6.2 The agent interface

Every agent implements the same method:

```python
def run(self, case_record: CaseRecord) -> AgentMessage: ...
```

An agent reads the fields it needs from the case record and writes **only to its own section**. It cannot gain tools by asking another agent.

### 6.3 The case record

Each report or journey has one **CaseRecord**: a schema-validated JSON object stored in the database. It is the single place where agents hand work to each other. The orchestrator reads specific fields and routes the record.

Every message between components is appended to a **trace log** with sender, receiver, content, timestamp and `latency_ms`. A recorded case can be replayed through any single agent for testing.

Example messages:

```json
// Incident Analysis -> case record (report r-102)
{"type": "physical_harassment", "severity": "high", "confidence": 0.62, "missing": ["time"]}

// Integrity -> Route Risk (route draft j-41)
{"verdict": "reject", "reasons": ["unsafe_claim"], "required": "use 'lowest reported exposure'"}
```

### 6.4 Report graph

```
user report
   |
 redact (regex tool)
   |
   +--> Incident Analysis ---+
   |                         |   (run in parallel)
   +--> Integrity checks ----+
                             |
              evidence-quality assessment (Integrity)
                             |
                     decision rules (orchestrator)
                             |
        hold | ask_follow_up | escalate | accept
```

- Integrity may send work back to Incident Analysis **at most once**.
- Accepted reports join aggregated map data. DBSCAN groups them into hotspots of at least 3 reports with coarsened centres.
- High-severity and disputed cases are **escalated to a human authority reviewer**. This is a decision rule, not an agent choice.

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
 rejected? -> Route Risk revises once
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
| Reports | `reports`, `report_messages`, `report_analysis`, `report_consents` |
| Identity | `reporter_identities` (restricted vault, separate from reports) |
| Evidence | `hotspots`, `hotspot_reports` (membership only) |
| Review | `cases`, `authority_actions` |
| System | `agent_traces`, `audit_log`, `places_cache` |

Key rules:

- A report **never stores reporter identity**. Identity lives only in the vault and is linked only if the user consented.
- Authority users reach only data in their agency's region, enforced by row-level security.
- Hotspots are stored on grid cells (H3 or geohash) with `country` and `region`, so map queries stay fast as data grows.

---

## 8. Rules that must hold (enforced in code)

1. **Minimum 3 reports per hotspot.** Areas below this show "not enough data".
2. **Location coarsening** (about 1 km) before any location reaches the map or an authority.
3. **Redaction first.** Names, phone numbers, emails and ID numbers are removed before any model sees the text.
4. **One-round cap** on each agent loop.
5. **Wording:** advice says "lowest reported exposure". It never says "safe". "Unknown" is never shown as "low".
6. **AI output is labelled as an estimate** and shown separately from the user's own words.
7. **Authority never sees** raw report text, traces or the reporter's identity (unless the reporter consented to share identity). The system only recommends. The authority decides and logs every action with who, when and why.
8. **No NIC numbers stored.** The NIC check is a basic eligibility check on the number's format. Keep only a verified flag and a timestamp, and discard the number. It does not prove identity. Verification must never be linked to report content.
9. **No secrets in the repository.** Use `.env` locally and `.env.example` for names only.
10. **Fictional data only** in tests, samples and demos.

These rules have tests in `tests/`. Do not weaken or skip them.

---

## 9. Authentication and roles

- Roles: `traveller` and `authority`.
- `app/core/auth.py` provides `get_current_user` and `require_role(...)`.
- In dev mode (`APP_ENV=dev`) a stub reads the role from a header. In any other environment the stub must reject.
- Production auth uses Supabase Auth with row-level security.
- Authority accounts are seeded demo accounts only. Never use real officer details.

---

## 10. Localisation

- Interface languages: the mobile app, the authority console and the tracking page use the same locale approach. Sri Lanka ships **Sinhala (`si`), Tamil (`ta`) and English (`en`)**.
- Locale files live in `app/shared/locales/`. `tests/test_locales_parity.py` fails if a key exists in one language but not the others. Untranslated placeholders use the marker `TODO_TRANSLATE`, which the test allows during development.
- Reports can be written in any language. The interface language and the report language are independent.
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
- Hotspots are stored on grid cells with `country` and `region`. The console loads only the cells inside the user's jurisdiction.
- The base map provider is a setting, and the map is wrapped in one shared component, so providers can change without touching feature code.

---

## 12. API surface (Phase 1 stubs)

Stubs return fixed data labelled `"stub": true`, validated by Pydantic response models. Replace the body, keep the contract.

| Area | Endpoints |
|---|---|
| System | `GET /health`, `GET /config/country/{code}` |
| Journeys | `POST /journeys/search-places`, `POST /journeys/routes`, `POST /journeys/start`, `POST /journeys/{id}/location`, `POST /journeys/{id}/stop` |
| Sharing | `POST /share-sessions`, `GET /track/{token}` |
| SOS | `POST /sos/trigger`, `GET /sos/nearby-police`, `GET /sos/emergency-numbers` |
| Reports | `POST /reports`, `POST /reports/{id}/followup`, `POST /reports/{id}/consent` |
| Hotspots | `GET /hotspots` |
| Authority (role: authority) | `GET /authority/cases`, `GET /authority/cases/{id}`, `POST /authority/cases/{id}/actions` (reason required), `GET /authority/hotspots`, `GET /authority/actions` |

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
| C | Authority API and console, LangGraph report and route graphs, trace log, evaluation and baseline |
| D | Auth (Supabase, NIC eligibility check), report intake, follow-up questions, consent, redaction, Whisper, Incident Analysis agent, shared schemas |

---

## 15. Known limitations (Phase 1)

- Synthetic data may not reflect how real reports are written. Results show behaviour, not real-world accuracy.
- Report counts reflect reporting rates as well as risk. A low count is not evidence of safety.
- The NIC check is a format check only and does not prove identity.
- Gesture-triggered SOS works while the app is open. Background triggering needs native work and is future work.
- Report text may reach the model provider. Redaction reduces but does not eliminate this.
- SOS notification to an authority is opt-in and notification only. Nothing is dispatched, and users are always told to call the national emergency number for real emergencies.
