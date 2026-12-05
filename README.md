# SafeStep

### An AI-Powered Safety Intelligence Platform

SafeStep helps women and girls who travel alone make better-informed journey decisions, starting in Sri Lanka. It turns incident reports into area-level safety insights, compares routes by what has been reported along them, and lets a traveller share a journey with someone they trust.

**SafeStep never claims that a place or route is safe.** It can only say which option has the lowest reported exposure. No reports in a place does not mean it is safe.

▶ [Demo video](project-demo.mp4) · [Proposal claims and where to check them](docs/CLAIMS.md) · [Changes from the proposal](#changes-from-the-proposal) · [Architecture diagram](docs/Architecture.md)

## What it does

| Feature | What works today |
| --- | --- |
| Accounts | Traveller signup and login (Supabase), up to 5 emergency contacts |
| SOS | Call a saved contact, or prepare an SMS with a 30-minute location link |
| Reporting | Text or voice report (voice in Sinhala, Tamil or English, transcribed by Whisper and checked by the reporter) → personal details redacted → review → submit, report history, support and legal guidance when enabled |
| Report analysis | Background AI analysis, duplicate and spam checks, serious or uncertain reports sent to an officer |
| Safety Map | Approximate reported areas (never individual reports), time-of-day filter |
| Journey planner | Walking and driving routes compared by reported exposure and time, a choice of extra time, AI route advice that is checked before it is shown |
| Live journey and sharing | Position followed on the phone; a private tracking link for an emergency contact only while sharing |
| Officer web console | Case queue, decisions with reasons, hotspot map, action log |

Still placeholders: SOS alert dispatch, nearby police lookup and AI follow-up questions after submission. Sinhala and Tamil text needs review by fluent speakers.

## Repository layout

| Folder | What it is | Details |
| --- | --- | --- |
| [`project/`](project) | Backend: FastAPI, LangGraph agents, Supabase migrations | [Backend README](project/README.md), [architecture](project/ARCHITECTURE.md) |
| [`frontend/`](frontend) | Traveller mobile app: Expo and React Native | [Mobile README](frontend/README.md) |
| [`webfrontend/`](webfrontend) | Web app for authorities (officer console and landing page): React and Vite | [Web README](webfrontend/README.md) |
| [`project/infra/osrm/`](project/infra/osrm) | Our own routing server (optional) | [Setup guide](project/docs/own-routing-server.md) |

## How it works

1. **Report.** Supported personal identifiers are redacted before the text is classified, translated and stored. Only an approximate location (about 1 km) or a district is kept.
2. **Check.** An analyst model and a reviewer model assess the report in the background, and separate checks flag likely duplicates and spam. Fixed rules decide which reports an officer must review.
3. **Map.** DBSCAN clusters accepted reports into areas. A report is left out if it is awaiting review, dismissed, flagged by the duplicate or spam checks, or classified as gibberish and not confirmed. District-only reports are never placed on the map.
4. **Route.** Places are found with Photon (OpenStreetMap data). Candidate routes come from OSRM and are scored against the reported areas. Fixed rules limit which routes may be suggested; the Route Risk agent writes the advice and the Integrity agent audits it. If it fails the check or the AI is unavailable, the app shows advice written from the route data.

More detail: [journeys, hotspots and sharing](project/docs/journeys-and-hotspots.md), [reporting contract](project/docs/reporting-contract.md), [authority API](project/docs/authority-api.md).

## Changes from the proposal

Also listed in [project details](docs/PROJECT_DETAILS.md#changes-from-the-proposal).

| Proposal said | What we built | Why | Where |
| --- | --- | --- | --- |
| Nominatim and OpenStreetMap data for places | **Photon** for place search and for naming hotspot areas. It uses the same OpenStreetMap data. **Geoapify** is the backup, used only when Photon cannot be reached and `GEOAPIFY_API_KEY` is set. Routing still uses OSRM on OpenStreetMap data, as proposed. | The public Nominatim service does not permit search-as-you-type, which the journey planner needs. Requests go through the backend, so the phone never calls the provider directly and queries are never logged. | [places.py](project/app/modules/journeys/places.py), [area_names.py](project/app/modules/hotspots/area_names.py), [journeys and hotspots](project/docs/journeys-and-hotspots.md#L125) |
| Voice reports in Singlish | Voice reports are recorded in Sinhala, Tamil or English, chosen before recording. A Singlish speaker picks English or Sinhala; typed Singlish is detected automatically. | Whisper accepts only one language code per recording, and has none for Singlish. | [VoiceInputModal.tsx](frontend/src/features/reporting/components/VoiceInputModal.tsx), [useVoiceCapture.ts](frontend/src/features/reporting/hooks/useVoiceCapture.ts) |
| Follow-up questions when details are missing | The time and street lighting are asked for before submitting. **AI follow-up questions after submission are still a placeholder.** | Not finished yet. | [reportContext.ts](frontend/src/features/reporting/reportContext.ts), [reports service](project/app/modules/reports/service.py) |
| Semantic duplicate detection across languages | Duplicates are flagged when the report text matches after normalisation. Reports in different languages are not matched. | Not finished yet. | [duplicates.py](project/app/agents/integrity/duplicates.py) |
| Each report or journey stored as a case record, with agent handoffs appended to a trace log | **Journeys only.** A journey is stored as a validated case record with its trace. A report is stored as database rows for the report, its analysis and its integrity result, not as a single case record. The analysis row's severity trace records only that the critic or reviser was unavailable; the severity stages themselves are written to the server log. | The unused report graph was removed, and report analysis runs as ordinary background jobs. | [013_route_advice_case_record.sql](project/app/db/migrations/013_route_advice_case_record.sql), [015_incident_analysis_severity_trace.sql](project/app/db/migrations/015_incident_analysis_severity_trace.sql), [job.py](project/app/agents/incident_analysis/job.py) |
| Two-way handoffs between the Integrity and Incident Analysis agents, capped at one round | **Not built.** Report analysis and the integrity checks run as separate background jobs. The one-round exchanges that exist are critic to severity reviser, and Integrity to Route Risk. The unused report graph was removed. | Our own evaluation found little gain from more agents on reports. | [job.py](project/app/agents/incident_analysis/job.py), [graphs.py](project/app/agents/orchestrator/graphs.py), [diagnosis](docs/multi-agent-diagnosis.md) |
| For sparse areas, show "not enough data" | The words "not enough data" are not shown. A route with nothing reported on it is labelled **No reports on it**, the map notes say a blank space does not mean a place is safe, and advice states how many reports it rests on when there are some. | The shorter label states exactly what is known. A route is still never called safe. | [journeys and hotspots](project/docs/journeys-and-hotspots.md), [rules.py](project/app/agents/orchestrator/rules.py) |
| Reviewers see no reporter identity | Officers see a reporter's contact details only while that reporter consents to sharing them, and only in the officer's own regions. | Consent lets an officer follow up a serious case. | [authority API](project/docs/authority-api.md) |
| Trusted contacts stored on the traveller's device | Contacts are stored in the traveller's account in Supabase, protected by row-level security. | They follow the account to a new phone. | [006_emergency_contacts.sql](project/app/db/migrations/006_emergency_contacts.sql) |
| One tap to call a contact or emergency services; SOS support | One tap calls a saved contact or prepares an SMS with a location link. **SOS alert dispatch, nearby police lookup and a one-tap emergency services call in the SOS screen are not built.** | Not finished yet. | [emergency feature](frontend/src/features/emergency), [SOS router](project/app/modules/sos/router.py) |

### Added beyond the proposal

| What | Notes | Where |
| --- | --- | --- |
| Legal information matched to the incident category | Off by default (`REPORT_TOOL_LEGAL_INFO_ENABLED`) | [legal_info](project/app/modules/legal_info) |
| Support resources in the traveller's language | Off by default (`REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`) | [support_resources](project/app/modules/support_resources) |
| Location sharing from SOS, with a tracking page that expires after 30 minutes | Separate from journey sharing | [SOS service](project/app/modules/sos/service.py) |
| Journey sharing with a tracking page for an emergency contact | Only a hash of the link is stored, and only the latest position | [journeys and hotspots](project/docs/journeys-and-hotspots.md) |

## Getting started

### What you need

| For | Install |
| --- | --- |
| Everything | Git |
| Backend | Python 3.11 or later (3.12 recommended) |
| Mobile app | Node.js 22.13 or later (24 LTS recommended), and Expo Go for SDK 58 on your phone |
| Web console | Node.js 22.12 or later |
| Accounts and saved data | A Supabase project |
| AI analysis and advice | A Groq API key |
| Own routing server (optional) | Docker Desktop, about 2 GB of disk space |

### 1. Backend

macOS or Linux, from the repository root:

```sh
cd project
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
```

Windows PowerShell, from the repository root:

```powershell
cd project
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Fill in `project/.env`. The example lists every setting with its default value; the blank ones are secrets or optional. The table below covers the ones you are likely to change.

| Setting | Needed for | Notes |
| --- | --- | --- |
| `NIC_HASH_PEPPER` | Starting the backend | Random secret, at least 32 characters |
| `REPORT_OWNER_PEPPER` | Starting the backend | A **different** random secret, at least 32 characters |
| `APP_ENV` | Local development | `dev`. The default is `production` |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | Signup, contacts, reports, live map data | Secret key stays on the backend |
| `GROQ_API_KEY` | Report preparation and analysis, AI advice | |
| `ROUTE_ADVICE_LLM_ENABLED`, `ROUTE_AUDIT_LLM_ENABLED` | AI route advice and its AI audit | `true` to turn on; off by default. Each uses your Groq allowance |
| `CORS_ORIGINS` | Web console on another address | Default `http://localhost:5173` |
| `TRACKING_PAGE_BASE_URL` | Journey links with a fixed address | Empty uses the address the app called |
| `OSRM_REGIONS` | [Own routing server](#own-routing-server-optional) | Optional |

Generate each pepper with:

```sh
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

On Windows use `py` instead of `python3`. **Everyone using the same database must use the same two peppers**, and they must not change afterwards. Get them from your team privately; never commit `.env`.

Start the backend from `project/`.

macOS or Linux:

```sh
.venv/bin/python -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

Windows PowerShell:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

| Part | Purpose |
| --- | --- |
| `main:app` | Loads the app in `project/main.py`, so run it from `project/` |
| `--reload` | Restarts on code changes. Leave it out in production |
| `--host 0.0.0.0` | Lets a phone on the same network reach the backend |
| `--port 8000` | Must match the address the apps use |

Check it at http://127.0.0.1:8000/health. All endpoints are listed at http://127.0.0.1:8000/docs.

Without Supabase and with `APP_ENV=dev`, the map shows labelled **demo** areas and journeys are kept in memory until the backend restarts. Signing in to the apps still needs Supabase.

### 2. Database

The backend does not change the database itself. Run the SQL files in [`project/app/db/migrations/`](project/app/db/migrations) in the Supabase SQL Editor, in number order, and read the [migration notes](project/app/db/migrations/README.md) first.

- **Shared team database:** do not run anything without checking with the team. Several files were renumbered after being applied, so running them again is wrong.
- Some numbers are used by two files (006, 007, 008, 010, 011, 012, 015). Run both on a new database.
- The map needs the reporting, incident analysis and integrity check tables. If it cannot read them, it shows an error instead of unchecked reports.

### 3. Mobile app

Copy `frontend/.env.example` to `frontend/.env` and set at least these:

```dotenv
EXPO_PUBLIC_DATA_MODE=api
EXPO_PUBLIC_API_BASE_URL=http://<computer-LAN-IP>:8000
EXPO_PUBLIC_SUPABASE_URL=https://<your-project>.supabase.co
EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=<publishable key>
```

Then:

```sh
cd frontend
npm ci
npm start
```

Scan the QR code with Expo Go.

- `EXPO_PUBLIC_DATA_MODE=mock` (the default) shows sample data without the backend. Login is always real.
- Find your computer's address with `ipconfig getifaddr en0` (macOS Wi-Fi) or `ipconfig` (Windows). `localhost` on a phone means the phone itself.
- Keep the phone and computer on the same network. On Windows, allow the backend through the firewall on private networks.
- Restart Expo after changing `.env`.
- Every `EXPO_PUBLIC_` value is visible inside the app. Never put secret keys or peppers there.
- A standalone Android build also needs `GOOGLE_MAPS_ANDROID_API_KEY`.

### 4. Web console

```sh
cd webfrontend
cp .env.example .env     # then fill in the public Supabase settings
npm install
npm run dev
```

Open http://localhost:5173. It shows sample cases unless `VITE_DATA_MODE=api`. Signing in needs an officer account: follow the [web console setup](webfrontend/README.md#setup).

## Own routing server (optional)

Without it the app uses a public routing server that routes cars only, so walking routes follow roads meant for cars. Our own server (OSRM with a Sri Lanka map) adds real walking routes. It only has to run on the computer that runs the backend.

Open Docker Desktop. On Windows, run steps 1 and 2 in an Ubuntu (WSL) terminal.

```sh
# 1. Build the map data (once; downloads about 145 MB)
cd project/infra/osrm
./prepare.sh

# 2. Start both routers
docker compose up -d
docker compose ps          # osrm-car and osrm-foot should show Up

# 3. Test: each reply should contain "code":"Ok"
curl "http://localhost:5100/route/v1/driving/79.8613,6.9022;79.8545,6.8915?overview=false"
curl "http://localhost:5101/route/v1/foot/79.8613,6.9022;79.8545,6.8915?overview=false"
```

4. Add this line to `project/.env`, then restart the backend:

   ```dotenv
   OSRM_REGIONS={"lk": {"drive": "http://localhost:5100", "walk": "http://localhost:5101"}}
   ```

5. Compare walking routes in the app, then check that the requests arrived. Look for lines containing `SafeStep`:

   ```sh
   docker compose logs --since 5m osrm-foot
   ```

| To | Run in `project/infra/osrm` |
| --- | --- |
| Start | `docker compose up -d` |
| Stop | `docker compose down` |
| Update the map | `docker compose down`, `./prepare.sh`, `docker compose up -d` |

Tested on a Mac (Apple silicon); Windows and Linux have not been tested yet. Troubleshooting: [full setup guide](project/docs/own-routing-server.md).

## Tests

| Part | Run |
| --- | --- |
| Backend (from `project/`) | `.venv/bin/python -m pytest -q` (Windows: `.\.venv\Scripts\python.exe -m pytest -q`) |
| Mobile app (from `frontend/`) | `npm run check` |
| Web console (from `webfrontend/`) | `npm run check` |


## Team

Nadhiya Nashath, Sathya Abeytunge, Anuki Wanniarachchi, Ravindi Fernando.
