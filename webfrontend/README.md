# SafeStep Web

The web side of SafeStep: a public **landing page** and the **authority (officer) console**. Travellers use the
mobile app in [`../frontend`](../frontend); the web is not a traveller product in this repository.

React 19, Vite, TypeScript, Tailwind CSS 4, react-i18next (English, Sinhala, Tamil).

## Status

| Part | State |
| --- | --- |
| Landing page (`/`) | Migrated from the earlier `frontend-web` repository, see [MIGRATION.md](MIGRATION.md) |
| Officer login (`/login`) | **Placeholder page only** |
| Authority console | **Not started** (see below) |

## Run it

Requires Node.js 22.12 or newer.

```bash
cd webfrontend
npm install
npm run dev      # http://localhost:5173 (the origin the backend allows by default)
npm run check    # typecheck, lint, tests
npm run build
```

Copy `.env.example` to `.env` when the console needs the backend and Supabase. Browser variables are public: never put a secret or service-role key in them.

## What still has to be built

Sources: [project/ARCHITECTURE.md](../project/ARCHITECTURE.md) (sections 2, 9, 11, 12) and
[project/README.md](../project/README.md). Owner of the console is C.

### 1. Officer sign-in (no sign-up)

- **There is no officer sign-up.** Public Supabase signups are disabled and `POST /auth/signup` creates
  travellers only (NIC-checked). Roles come from backend-managed `app_metadata.role`; officer and admin
  provisioning is not implemented yet and needs an agreed process with B and D.
- Sign in with Supabase `signInWithPassword` and the publishable key, then call `GET /auth/me` and allow the
  console only when `role` is `officer`. The backend returns 403 for other roles.
- Never seed demo accounts with real officer details.

### 2. Console screens

| Screen | Backend |
| --- | --- |
| Case queue and case detail | `GET /authority/cases`, `GET /authority/cases/{id}` |
| Hotspot map | `GET /authority/hotspots` (grid cells inside the officer's jurisdiction) |
| Actions with reasons | `POST /authority/cases/{id}/actions`, a non-blank reason is mandatory |
| Action log | `GET /authority/actions` |

### 3. Rules the UI must respect

- The system only recommends; the officer decides, and every action is logged with who, when and why.
- Officers never see raw report text, agent traces or the reporter's identity, unless the reporter consented
  to share identity (then only current account name and email, resolved by the backend).
- No raw coordinates. District-only reports count in district totals but are never plotted as incident
  points or hotspots; only `coarse_point` reports are mapped.
- High-severity and disputed cases arrive already escalated; the UI shows that state, it does not decide it.
- Authority list routes may take only `limit` and `cursor` (opaque) as query parameters.
- The interface uses the same `en`/`si`/`ta` approach as the mobile app; read the country record from
  `GET /config/country/{code}` rather than hard-coding Sri Lanka.
- The backend's authority country/region filter is a placeholder, not verified jurisdiction authorization.

### 4. Open decisions

- Landing-page copy is still the traveller wording ("Report an incident", "Who it is for"). It has no buttons;
  the header's "Log in" is the only entry point. The text needs an officer-oriented rewrite.
- The tracking page (`GET /track/{token}`, contact view) is in the architecture diagram, owned by A. The
  earlier web repository has one (`SharedEmergencyLocationPage`); decide whether it belongs here.
