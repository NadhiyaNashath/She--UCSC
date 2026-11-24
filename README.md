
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
