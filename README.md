
# SafeStep

### An AI-Powered Safety Intelligence Platform

SafeStep is an AI-powered safety platform designed to address women's safety concerns. It aims to transform incident reports and contextual information into actionable safety insights, helping users make more informed decisions about their personal safety and daily journeys.

By combining artificial intelligence, geospatial analysis, and community-driven incident reporting, SafeStep identifies potentially unsafe areas, detects incident patterns, and provides risk-aware route recommendations.


## Getting Started

### Backend Setup

On Windows PowerShell, run this from the repository root once the backend environment is configured:

```powershell
cd project
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 0.0.0.0 --port 8000
```

For first-time setup, run these commands from `project/` before starting the server:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Fill in the required backend settings in the ignored `project/.env`; the example contains names only. Configure `NIC_HASH_PEPPER` before startup, and the Supabase settings and database migrations before using signup. Keep backend secrets out of frontend configuration. See [backend setup and configuration](project/README.md) for details and macOS/Linux commands.

Why this startup command is used:

| Part | Purpose |
| --- | --- |
| `.\.venv\Scripts\python.exe` | Uses the backend's virtual environment and installed dependencies without needing to activate it. |
| `-m uvicorn` | Runs Uvicorn using that same Python environment. |
| `main:app` | Loads the FastAPI object named `app` from `project/main.py`; run from `project/` so the module can be found. |
| `--reload` | Restarts the server when backend code changes during development. Omit it for production. |
| `--host 0.0.0.0` | Listens on all network interfaces so Expo Go on a physical phone can reach the backend over the LAN. Uvicorn's loopback default only accepts connections from the backend computer. |
| `--port 8000` | Explicitly selects the API port, which must match the frontend API base URL. This is also Uvicorn's default. |

The backend will be available at:

- **API:** http://127.0.0.1:8000
- **API Documentation:** http://127.0.0.1:8000/docs
- **Health Check:** http://127.0.0.1:8000/health

Those addresses are for the backend computer. For Expo Go on a physical phone, set `EXPO_PUBLIC_API_BASE_URL` in `frontend/.env` to `http://<computer-LAN-IP>:8000`, keep the phone and computer on the same network, and restart Expo after changing the setting. `localhost` on the phone refers to the phone itself; `0.0.0.0` is a listening address, not the address to enter in the app. If connections are blocked, allow the backend through Windows Firewall on the private network.


## Reporting contract and privacy design

The approved reporting design uses **Groq Whisper whisper-large-v3** for speech-to-text and **Groq-hosted faithful English translation** after the reporter edits/confirms her transcript and the server redacts it. Groq is the only Phase 1 provider; no fallback or Google Cloud speech/translation setup is used. The project owner must confirm Groq organization/feature **Zero Data Retention** for both audio and text inference before real voice/model-bound text; until confirmed use fictional voices and already-redacted fictional text only. A configured API key does not establish ZDR. Sinhala/Tamil and mixed-language accuracy and translation quality remain unverified.

Audio is PCM captured in phone memory (maximum 55 seconds and 10 MB), uploaded once and wrapped as WAV in backend memory; no disk files, spooling, logs or retries. Prepare is synchronous: confirmed text -> redact -> classify -> translate under an approximately 30-second deadline, then review redacted source beside English labelled Machine translated. Text sends no language; voice uses a changeable interface-derived hint, never an automatic stored-language assertion. Full agents remain background-only.

The server stores only redacted source and English. Raw coordinates are coarsened immediately inside prepare and never flow downstream or into errors/logs. A reports row contains no user ID or owner hash: private HMAC ownership is separate from the restricted, revocable consent link used to resolve account name/email at view time. Default is anonymous; every versioned consent choice is recorded. NIC registry is never linked to reporting. Idempotency prevents duplicate creates/additions; withdraw/delete remove evidence from hotspots and suppress stale aggregates below the three-report threshold. Encrypted account-bound phone drafts may hold her own unredacted text, never audio/raw coordinates; clear on successful submit/logout/Start over and exclude backups/sync. An unlocked signed-in phone can expose the draft.

Backend-only **GROQ_API_KEY** and **REPORT_OWNER_PEPPER** are listed by name in project/.env.example. Never put them in frontend settings. The owner pepper follows the NIC pepper rules (distinct stable secret, at least 32 characters, no fallback, required outside tests); runtime settings/startup checks for the new names are future work. No values or key-path values are supplied here.

Status: shared schemas and the isolated classifier tool exist; new reporting endpoints, database implementation, native memory-only voice, encrypted offline storage and mobile integration are **planned, not enabled**. Before enabling prepare/create/additions, the future app-wide RequestValidationError handler and tests must prove 422 responses/logs expose only safe field/type diagnostics, never report text or coordinates. See the [backend contract](project/docs/reporting-contract.md), [B's table requirements](project/docs/reporting-tables.md), [mobile plan](frontend/docs/reporting-contract-mobile.md) and [backend README](project/README.md) for the full design and pending release gates.


Reporting location clarification (design, pending code alignment): district-only reports count only in district-level totals and are never mapped as incident points, clustered into hotspots or used for route exposure. Only eligible location_kind=coarse_point reports supply spatial evidence; district administrative reference points must never substitute for incidents. Four-decimal reference formatting does not imply accuracy. All district map displays require manual spot-checking first; see the backend district-reference documentation. Reports routes still allow no queries; authority list pagination has only the limit/cursor allowlist with a required future route-inspection test for owner C.
