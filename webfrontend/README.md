# SafeStep Web

The web side of SafeStep: a public **landing page** and the **authority (officer) console**. Travellers use the
mobile app in [`../frontend`](../frontend); the web is not a traveller product in this repository.

React 19, Vite, TypeScript, Tailwind CSS 4, react-i18next (English, Sinhala, Tamil).

## Status

| Part | State |
| --- | --- |
| Landing page (`/`) | Migrated from the earlier `frontend-web` repository, see [MIGRATION.md](MIGRATION.md) |
| Officer login (`/login`) | Done: Supabase Auth, officer role only, confirmed with `GET /auth/me` |
| Console (`/console`) | Protected placeholder page; screens **not started** (see below) |

## Run it

Requires Node.js 22.12 or newer.

```bash
cd webfrontend
npm install
npm run dev      # http://localhost:5173 (the origin the backend allows by default)
npm run check    # typecheck, lint, tests
npm run build
```

## Authentication

Same Supabase project and pattern as the mobile app ([frontend/docs/mobile-authentication.md](../frontend/docs/mobile-authentication.md)),
with the role gate set to `officer`:

1. `/login` calls Supabase `signInWithPassword` directly. There is no backend login endpoint and **no sign-up**.
2. A session whose `app_metadata.role` is not `officer` is signed out immediately ("not an officer account").
3. The app then calls `GET /auth/me` with `Authorization: Bearer <access token>`. The backend verifies the JWT
   and reads the officer's `profiles` row. Any failure (403, 404 no profile, backend down) signs the session out.
4. `/console/*` is behind a route guard. Logout is Supabase `signOut({ scope: 'local' })`.

The session is kept in `sessionStorage`, so it ends when the tab closes (officers may share machines). Tokens
are read from the SDK per request and are never kept in React state or URLs. The role check in the browser is
for usability only; the backend enforces roles on every authority route.

### Setup

1. Copy `.env.example` to `.env` and set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` to the **same**
   values as `SUPABASE_URL` / `SUPABASE_PUBLISHABLE_KEY` in `project/.env` (and `EXPO_PUBLIC_SUPABASE_*` in
   `frontend/.env`). Set `VITE_API_BASE_URL` to the backend origin. Restart `npm run dev` after changes.
2. Start the backend (root README). Its default `CORS_ORIGINS` already allows `http://localhost:5173`; if you
   set `CORS_ORIGINS` yourself, include that origin.
3. Create a **fictional** test officer (officer provisioning is not built yet, so this is manual). In the
   Supabase dashboard, Authentication → Users → Add user, with a fictional email and "Auto confirm" on. Then
   in the SQL editor:

   ```sql
   update auth.users
     set raw_app_meta_data = raw_app_meta_data || '{"role": "officer"}'
     where email = 'officer@example.com';
   insert into public.profiles (id, country)
     select id, 'LK' from auth.users where email = 'officer@example.com';
   ```

   Never use real officer details. Log in at http://localhost:5173/login; you should land on `/console`.
   A traveller account from the mobile app is rejected.

Browser variables are public: never put a secret or service-role key in them.

## What still has to be built

Sources: [project/ARCHITECTURE.md](../project/ARCHITECTURE.md) (sections 2, 9, 11, 12) and
[project/README.md](../project/README.md). Owner of the console is C.

### 1. Officer provisioning

Login is done (see above). **There is no officer sign-up**: public Supabase signups are disabled and
`POST /auth/signup` creates travellers only. Officer and admin provisioning (setting `app_metadata.role` and
creating the `profiles` row) is not implemented and needs an agreed process with B and D; until then use the
manual SQL above.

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
- New officer-specific strings (login title, console, the officer role and profile errors) exist in English
  only; Sinhala and Tamil fall back to English until translated. Shared auth strings reuse the mobile app's
  reviewed `si`/`ta` text.
- The tracking page (`GET /track/{token}`, contact view) is in the architecture diagram, owned by A. The
  earlier web repository has one (`SharedEmergencyLocationPage`); decide whether it belongs here.
