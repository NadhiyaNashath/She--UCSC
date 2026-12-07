# SafeStep

### An AI-Powered Safety Intelligence Platform

SafeStep helps women and girls who travel alone make better-informed journey decisions, starting in Sri Lanka. It turns incident reports into area-level safety insights, compares routes by what has been reported along them, and lets a traveller share a journey with someone they trust.

**SafeStep never claims that a place or route is safe.** It can only say which option has the lowest reported exposure. No reports in a place does not mean it is safe.

▶ [Demo video](project-demo.mp4) · [Proposal claims and where to check them](docs/CLAIMS.md) · [Changes from the proposal](#changes-from-the-proposal) · [Reused components](#reused-components) · [Architecture diagram](docs/Architecture.md)

## What it does

| Feature | What works today |
| --- | --- |
| Accounts | Traveller signup and login (Supabase), up to 5 emergency contacts |
| SOS | Open the dialer for Police 119 or call a saved contact, or prepare an SMS with a 30-minute location link |
| Reporting | Text or voice report (voice in Sinhala, Tamil or English, transcribed by Whisper and checked by the reporter) → personal details redacted → review → submit, report history, support and legal guidance when enabled |
| Report analysis | Background AI analysis, duplicate and spam checks, serious or uncertain reports sent to an officer |
| Recurring incidents | After migration 025 and enabling the worker: grouped area/type cases for officer review, conservative event counting, and reviewed area warnings on the mobile map. [Setup and thresholds](project/docs/recurring-incidents.md) |
| Safety Map | Approximate reported areas (never individual reports), time-of-day filter |
| Journey planner | Walking and driving routes compared by reported exposure and time, a choice of extra time, AI route advice that is checked before it is shown, police stations along each route, and extra support when every route passes reported areas |
| Live journey and sharing | Position followed on the phone; a warning before a reported area, also with no route planned; a private tracking link for an emergency contact only while sharing, which warns the contact when she is overdue |
| Officer web console | Case queue, decisions with reasons, hotspot map, action log |

Still placeholders: SOS alert dispatch and the SOS screen's nearby police lookup (police stations along a planned route are shown). Sinhala and Tamil text needs review by fluent speakers.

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
| Follow-up questions when details are missing | The time and street lighting are asked for before submitting. **After submission, the app asks up to three multiple-choice questions about the details the analysis found missing** (what happened, time, kind of place, who it was, witnesses). The model writes them and code checks them before they are shown; Sinhala and Tamil reports get fixed, reviewed questions for now. Answers re-run the analysis once; every question can be skipped. | Choices only, so nothing the reporter types needs redaction, and a report's text cannot steer what is asked. In a check the model's Sinhala options were unclear, so it writes English only until a fluent speaker reviews its Sinhala and Tamil. | [followup_questions.py](project/app/agents/incident_analysis/followup_questions.py), [ReportFollowupsScreen.tsx](frontend/src/features/reporting/screens/ReportFollowupsScreen.tsx), [022_followup_questions.sql](project/app/db/migrations/022_followup_questions.sql) |
| Semantic duplicate detection across languages | Original and prepared English text are compared after normalisation. Near-duplicates use at least 80% Jaccard token overlap with known matching time and coarse area. Sinhala/Tamil reports can match through their saved English translations. | Deterministic review flags, not general semantic equivalence; translation quality limits coverage. Neither report is automatically rejected or merged. | [duplicates.py](project/app/agents/integrity/duplicates.py) |
| Each report or journey stored as a case record, with agent handoffs appended to a trace log | **Yes; a report's record is split across its rows.** A journey is stored as a validated case record with its trace. A report runs through the report graph as a validated case record, and each handoff is appended to its trace. After the analysis is saved, the handoffs are stored with it (migration 023): each agent's message in order, then the revision count, decision and officer-case priority. `scripts/show_trace.py` prints them. | The stored trace is report-derived data, so it holds only codes, numbers and booleans (the database refuses any string that is not one word), is cleared on a re-run or withdrawal, is deleted with the report, and is hidden from the officer console. Until 023 is applied the handoffs are only in the server log. | [report_pipeline.py](project/app/agents/orchestrator/report_pipeline.py), [graphs.py](project/app/agents/orchestrator/graphs.py), [013_route_advice_case_record.sql](project/app/db/migrations/013_route_advice_case_record.sql), [015_incident_analysis_severity_trace.sql](project/app/db/migrations/015_incident_analysis_severity_trace.sql), [023_report_agent_trace.sql](project/app/db/migrations/023_report_agent_trace.sql), [show_trace.py](project/scripts/show_trace.py) |
| Two-way handoffs between the Integrity and Incident Analysis agents, capped at one round | **Built and live for reports.** Every new report and every tap-details re-run goes through the report graph: Incident Analysis, then Integrity checks the analysis, then at most one re-run when Integrity finds missing information or empty required fields that the analysis did not report. The re-run receives only a fixed reason code and never lowers severity or drops a red flag. A report already sent to an officer at high priority is not sent back, so a re-run never delays an urgent case. Only the final analysis is saved. Analysis and Integrity run one after the other, not in parallel. The other one-round exchange is Integrity to Route Risk; the critic to severity reviser exchange exists but is off by default. | Integrity's report findings are about completeness, so the handoff improves the follow-up flag and the missing details, not type or severity; our evaluation found no accuracy gain from more agents re-checking the same text. Integrity compares the finished analysis, so it runs after it. | [report_pipeline.py](project/app/agents/orchestrator/report_pipeline.py), [graphs.py](project/app/agents/orchestrator/graphs.py), [node.py](project/app/agents/incident_analysis/node.py), [job.py](project/app/agents/incident_analysis/job.py), [diagnosis](docs/multi-agent-diagnosis.md) |
| For sparse areas, show "not enough data" | The words "not enough data" are not shown. A route with nothing reported on it is labelled **No reports on it**, the map notes say a blank space does not mean a place is safe, and advice states how many reports it rests on when there are some. | The shorter label states exactly what is known. A route is still never called safe. | [journeys and hotspots](project/docs/journeys-and-hotspots.md), [rules.py](project/app/agents/orchestrator/rules.py) |
| Reviewers see no reporter identity | Officers see a reporter's contact details only while that reporter consents to sharing them, and only in the officer's own regions. | Consent lets an officer follow up a serious case. | [authority API](project/docs/authority-api.md) |
| Trusted contacts stored on the traveller's device | Contacts are stored in the traveller's account in Supabase, protected by row-level security. | They follow the account to a new phone. | [006_emergency_contacts.sql](project/app/db/migrations/006_emergency_contacts.sql) |
| One tap to call a contact or emergency services; SOS support | The SOS screen opens the dialer for Police 119, calls a saved contact or prepares an SMS with a location link. **SOS alert dispatch and nearby police lookup are not built.** | Dispatch and nearby-police lookup are not finished yet. | [emergency feature](frontend/src/features/emergency), [SOS router](project/app/modules/sos/router.py) |

### Added beyond the proposal

| What | Notes | Where |
| --- | --- | --- |
| Legal information matched to the incident category | Off by default (`REPORT_TOOL_LEGAL_INFO_ENABLED`) | [legal_info](project/app/modules/legal_info) |
| Support resources in the traveller's language | Off by default (`REPORT_TOOL_SUPPORT_RESOURCES_ENABLED`) | [support_resources](project/app/modules/support_resources) |
| Location sharing from SOS, with a tracking page that expires after 30 minutes | Separate from journey sharing | [SOS service](project/app/modules/sos/service.py) |
| Journey sharing with a tracking page for an emergency contact | Only a hash of the link is stored, and only the latest position | [journeys and hotspots](project/docs/journeys-and-hotspots.md) |
| Police stations along a planned route | Stations within 300 m of each route from OpenStreetMap data, marked on the map; Route Risk can look them up but they never decide the pick | [journeys and hotspots](project/docs/journeys-and-hotspots.md) |
| Support when every route passes reported areas | A folded "no route avoids every reported area" card that opens to another time of day with clearly fewer reports | [journeys and hotspots](project/docs/journeys-and-hotspots.md) |
| Overdue alert on the tracking page | Worked out on the server, so it shows even if her phone stops sending; only while sharing | [journeys and hotspots](project/docs/journeys-and-hotspots.md) |
| Warning before a reported area, on a planned route or (Watch around me) in the direction of travel | Phone only, nothing sent; with the app open | [journeys and hotspots](project/docs/journeys-and-hotspots.md#4-live-journey-and-sharing) |

## Reused components

SafeStep builds on the following software, map data, models and hosted services. The roles below reflect the current implementation; licence and service-term sources were checked on **5 December 2026**. Dependency versions are recorded in [backend requirements](project/requirements.txt), the [mobile package manifest](frontend/package.json), and the [web package manifest](webfrontend/package.json).

### Routing, maps, AI and data services

| Component | What it does in SafeStep | Licence or applicable terms |
| --- | --- | --- |
| **OSRM** | Generates candidate routes, distances and travel times. The optional self-hosted setup provides separate driving and walking profiles. | Software: [BSD-2-Clause](https://github.com/Project-OSRM/osrm-backend/blob/master/LICENSE.TXT). OpenStreetMap road data has separate ODbL terms below. Public-server access follows the [OSRM demo-server usage policy and linked operator terms](https://github.com/Project-OSRM/osrm-backend/wiki/Api-usage-policy). |
| **Photon** | Searches place names for journey planning and reverse-geocodes approximate hotspot-area names. | Software: [Apache-2.0](https://github.com/komoot/photon/blob/master/LICENSE). Its OpenStreetMap data retains ODbL obligations. The [public demo-server conditions](https://github.com/komoot/photon#demo-server) allow reasonable request volumes, with throttling and no availability guarantee. |
| **Geoapify** | Backup place search when Photon cannot be reached and a backend API key is configured. | Hosted API: [Geoapify Terms and Conditions](https://www.geoapify.com/terms-and-conditions/), including plan quotas. OpenStreetMap attribution is required; Geoapify attribution is also required on the free plan. |
| **OpenStreetMap data and tiles** | Supplies underlying road/place data and the background tiles for the officer web map and shared tracking pages. | Map database: [ODbL-1.0 and attribution requirements](https://www.openstreetmap.org/copyright). Requests to `tile.openstreetmap.org` also follow the [Tile Usage Policy](https://operations.osmfoundation.org/policies/tiles/): visible attribution, appropriate request identification and caching, and no bulk downloading or offline prefetch. |
| **Groq-hosted `openai/gpt-oss-20b`** | Configured text model for report translation/analysis and route advice/audit when enabled. SafeStep supplies the prompts, tools, orchestration and validation. | Model: [Apache-2.0](https://github.com/openai/gpt-oss/blob/main/LICENSE) and the [gpt-oss usage policy](https://github.com/openai/gpt-oss/blob/main/USAGE_POLICY). Hosted API use is additionally governed by the Groq terms below. |
| **Groq-hosted `whisper-large-v3`** | Transcribes recorded report audio in the backend before the report-preparation flow. | OpenAI's original Whisper code and weights are released under the [MIT licence](https://github.com/openai/whisper#license). Access through Groq is additionally governed by the Groq terms below. |
| **Supabase** | Provides account authentication and the hosted PostgreSQL database for profiles, contacts, reports, journeys and officer data; migrations define access controls and row-level security. | Platform repository: [Apache-2.0](https://github.com/supabase/supabase/blob/master/LICENSE); the used [JavaScript](https://github.com/supabase/supabase-js/blob/master/LICENSE) and [Python](https://github.com/supabase/supabase-py/blob/main/LICENSE) clients are MIT. Hosted use follows [Supabase Terms of Service](https://supabase.com/terms). Individual platform components retain their own licences. |
| **LangGraph** | Coordinates the route-advice workflow, including evidence assessment, drafting, Integrity audit, one revision and fallback. | [MIT](https://github.com/langchain-ai/langgraph/blob/main/LICENSE). The live incident-analysis job is orchestrated separately in backend code. |
| **scikit-learn DBSCAN** | Groups geographically nearby eligible incident reports into reported areas for the safety map and route-exposure calculations. | scikit-learn's implementation: [BSD-3-Clause](https://github.com/scikit-learn/scikit-learn/blob/1.7.2/COPYING). SafeStep defines the eligibility rules, clustering settings and privacy/coarsening behaviour. |
| **Leaflet** | Renders interactive maps in the officer web console and browser-based tracking pages. | Leaflet 1.9.4: [BSD-2-Clause](https://github.com/Leaflet/Leaflet/blob/v1.9.4/LICENSE). Map data and tile services have their own terms above. |

Both Groq-hosted models are accessed under the [Groq Services Agreement](https://console.groq.com/docs/legal/services-agreement), [Acceptable Use and Responsible AI Policy](https://console.groq.com/docs/legal/ai-policy), and the account's service limits. Model licences and API-hosting terms apply separately; Groq's website-only terms are not the API agreement.

### Main app frameworks and development tools

| Component | What it does in SafeStep | Licence |
| --- | --- | --- |
| **FastAPI** | Implements backend HTTP endpoints and generated API documentation. | [MIT](https://github.com/fastapi/fastapi/blob/master/LICENSE). |
| **Pydantic** | Validates API input/output, configuration and shared records exchanged by agents. | [MIT](https://github.com/pydantic/pydantic/blob/main/LICENSE). |
| **Uvicorn** | Runs the FastAPI application as an ASGI server. | [BSD-3-Clause](https://github.com/encode/uvicorn/blob/master/LICENSE.md). |
| **React** | Provides the component model for the web console and the React Native mobile app. | [MIT](https://github.com/facebook/react/blob/main/LICENSE). |
| **React Native** | Implements the traveller app's native mobile screens and interactions. | [MIT](https://github.com/facebook/react-native/blob/main/LICENSE). |
| **Expo SDK** | Supplies mobile development/build tooling and device APIs, including audio recording, location and secure storage. | SDK source: [MIT](https://github.com/expo/expo/blob/main/LICENSE). |
| **react-native-maps** | Displays native maps, route lines and reported-area overlays in the traveller app. | Library: [MIT](https://github.com/react-native-maps/react-native-maps/blob/master/LICENSE). The selected native map provider's SDK/service terms apply separately; this is distinct from Leaflet's OpenStreetMap tile usage. |
| **Vite** | Runs the web development server and builds the officer console/landing page. | [MIT](https://github.com/vitejs/vite/blob/main/LICENSE). |
| **Tailwind CSS** | Provides utility-based styling for the web app. | [MIT](https://github.com/tailwindlabs/tailwindcss/blob/main/LICENSE). |
| **TypeScript** | Adds static type checking to the mobile and web source code. | [Apache-2.0](https://github.com/microsoft/TypeScript/blob/main/LICENSE.txt). |

Redistributed dependencies must retain the notices required by their respective licences. Maps retain the required provider/data attribution. Hosted-service terms, quotas and required attribution are separate from the software licences.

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
| `APP_ENV` | Local development | `dev` only without Supabase or with a local one; the backend refuses to start with `dev` and a hosted `SUPABASE_URL`. Otherwise `production`, the default |
| `SUPABASE_URL`, `SUPABASE_SECRET_KEY` | Signup, contacts, reports, live map data | Secret key stays on the backend |
| `GROQ_API_KEY` | Report preparation and analysis, AI advice | |
| `ROUTE_ADVICE_LLM_ENABLED`, `ROUTE_AUDIT_LLM_ENABLED` | AI route advice and its AI audit | `true` to turn on; off by default. Each uses your Groq allowance |
| `CORS_ORIGINS` | Web console on another address | Default `http://localhost:5173` |
| `TRACKING_PAGE_BASE_URL` | Journey share links | Required unless `APP_ENV=dev`. On a LAN: `http://<computer-LAN-IP>:8000` |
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

Check it at http://127.0.0.1:8000/health. With `APP_ENV=dev`, all endpoints are listed at http://127.0.0.1:8000/docs.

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

### When your network changes

The phone and the share link reach the backend by your computer's address, which can change when you join another network. If it is the same as in your `.env` files, just start the backend and the app.

| Setting | File | Used for |
| --- | --- | --- |
| `EXPO_PUBLIC_API_BASE_URL` | `frontend/.env` | Where the app sends its requests |
| `TRACKING_PAGE_BASE_URL` | `project/.env` | The start of journey share links |

On macOS (Wi-Fi), from the repository root:

```sh
IP=$(ipconfig getifaddr en0); echo $IP
sed -i '' "s|^TRACKING_PAGE_BASE_URL=.*|TRACKING_PAGE_BASE_URL=http://$(echo $IP | tr . -).nip.io:8000|" project/.env
sed -i '' "s|^EXPO_PUBLIC_API_BASE_URL=.*|EXPO_PUBLIC_API_BASE_URL=http://$IP:8000|" frontend/.env
```

Then restart both: stop the backend with Ctrl+C and start it again, and start the app with `npm start -- --clear`.

- The `sed` lines only change lines that already exist in the two files. No output means they ran.
- [nip.io](https://nip.io) is a public name service: `192-168-1-20.nip.io` resolves to `192.168.1.20`. If the link does not open on your network, use `http://<IP>:8000` instead.
- On Windows, find the address with `ipconfig` and edit the two lines by hand.
- Check from the phone's browser: `http://<IP>:8000/health` should show healthy. If it does not, some public networks block devices from reaching each other; use a phone hotspot and run the steps again.
- A share link with a local address opens only on the same network.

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
