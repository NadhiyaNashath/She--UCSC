# SafeStep Web

The web side of SafeStep: a public **landing page** and the **authority (officer) console**. Travellers use the
mobile app in [`../frontend`](../frontend); the web is not a traveller product in this repository.

React 19, Vite, TypeScript, Tailwind CSS 4, react-i18next (English, Sinhala, Tamil).

## Status

| Part | State |
| --- | --- |
| Landing page (`/`) | Migrated from the earlier `frontend-web` repository, see [MIGRATION.md](MIGRATION.md) |
| Officer login (`/login`) | Done: Supabase Auth, officer role only, confirmed with `GET /auth/me` |
| Console: case queue and case detail (`/console/cases`) | UI done. **Demo** with sample data; the backend is a stub |
| Console: hotspot map (`/console/map`) | UI done. **Demo** with sample data; backend cells have no positions yet |
| Console: actions with reasons, action log (`/console/actions`) | UI done. **Demo**: nothing is stored in either data mode |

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

1. Copy `.env.example` to `.env` (optionally set `VITE_DATA_MODE`, see [Data modes](#data-modes)) and set `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY` to the **same**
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

## Authority console

| Screen | What it does |
| --- | --- |
| Case queue | Filters (needs review, waiting, closed, all). Higher severity first, then unknown, so unknown is never treated as low; then longest waiting |
| Case detail | Why it was escalated, AI summary labelled as an estimate, evidence-quality note, incident type, severity, approximate area, time, language, reporter identity only under consent, earlier actions on the case |
| Actions with reasons | Confirm, dismiss or request more information. A non-blank reason (max 1000 characters) is required, with a review step before recording. Never retried automatically; after an uncertain failure the officer is told to check the log |
| Hotspot map | Drill-down: district circles (sum of their published cells), then the district’s ~1 km cells shaded by report count (navy ramp), then what was reported in one cell. A matching list works at every level. Cells under 3 reports are dropped. District totals are never plotted; a total of 3 or more opens its escalated district-only cases |
| Action log | When, who, case, action and why. No edit or delete. Rows stack on phones |

**What a cell shows.** Counts by incident type and by time of day over all its reports (no per-report rows, text,
dates or type-by-time table), then the cases from that cell that were escalated to a person, with their AI summaries
and a link to each. Reports that were not escalated cannot be opened. The open level is in the address
(`?district=&cell=`), so the browser’s Back button works and a case opened from the map links back to it.

**To agree:** counts by type or time can be 1 even though the cell has at least 3 reports. Decide whether small
sub-counts must be hidden before real data is used.

A confirmed or dismissed sample case offers no further actions. Whether a decided case can be reopened is not agreed.

### Data modes

`VITE_DATA_MODE` works like the mobile app's `EXPO_PUBLIC_DATA_MODE`. Login is always real, and `api` mode never
falls back to sample data. Any other value stops the app at start-up.

| Mode | Behaviour |
| --- | --- |
| `mock` (default) | Fictional sample cases, cells and log entries. There is no on-screen banner: sample IDs start with `SAMPLE-` or `sample-`, and recording an action says nothing was saved. Actions live in memory and are lost on logout, reload or leaving the console |
| `api` | Calls `/authority/*` with the officer token and no query parameters. Fields the backend does not send show as "Not provided" |

Both modes read the map region and district names from `GET /config/country/{code}`, so the backend must be running.

### Languages

The console is in English, Sinhala and Tamil. `src/test/translations.test.tsx` fails if a string is missing in one
language, if placeholders differ, or if English appears on the console pages it renders in Sinhala or Tamil.

- **Adding a string:** add the key to all three language files. Keep errors in state as keys, not translated text,
  so they follow the language switcher.
- **Adding a country:** add its name under `countries` in each `console.json` (otherwise the configured name shows).
- **Dates:** Chrome has no Sinhala date data, so `dateFormats.ts` writes numeric dates when a browser lacks the
  language.
- **Not translated:** the SafeStep name, record and grid cell IDs, people’s names, text an officer typed, the
  OpenStreetMap credit and the place names drawn on the map tiles.

Code: screens in `src/features/authority/`, data in `src/services/authority/` (`index.ts` picks the source, `types.ts`
holds the UI models, `apiSource.ts` mirrors the backend schemas). The UI models are **provisional**, not an agreed
API contract. `apiSource.ts` drops every field it does not list, so unexpected report text, identity or coordinates
cannot reach the screen.

The map uses Leaflet with OpenStreetMap tiles, set in `src/config/maps.ts`. Tile requests reveal which area is being
viewed to the tile provider; no case data is sent. Review the
[OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/) or change provider before deployment.

### Backend changes needed (owner C, with B for storage)

| Route | Today | Needed by the UI |
| --- | --- | --- |
| `GET /authority/cases`, `/{id}` | `id`, `status: stub_hold`, `summary` | Statuses, incident type, severity, evidence-quality note, escalation reasons, district or grid cell id, time period/date, received time, report language, consent-resolved identity |
| `POST /authority/cases/{id}/actions` | `country`, `region`, `reason`; extra fields rejected | A `decision` field (confirm, dismiss, request more information). **Until then the chosen decision is not sent**, and the UI says so |
| `GET /authority/actions` | `id`, `case_id`, `reason` | Decision, officer and timestamp, plus `limit`/`cursor` pagination (the UI has no paging yet) |
| `GET /authority/hotspots` | `cell_id`, `report_count` | Published cell centre and size, district, and district-only totals (null below 3) |
| Cell breakdown (no route yet) | None | An agreed route returning a published cell’s counts by incident type and time period. Until then API mode says the breakdown is not provided |
| All of the above | `country`/`region` query filter placeholder | Verified jurisdiction authorization; only `limit` and `cursor` as query parameters |

Also required before real data: durable append-only storage for actions, and a rule that officers' reasons are
checked or redacted for personal details (the UI only asks them not to include any).

When a field is added, extend the zod schema in `apiSource.ts`, set `sendsDecision` once the decision is accepted,
and agree the final shapes with the owners.

## What still has to be built

Sources: [project/ARCHITECTURE.md](../project/ARCHITECTURE.md) (sections 2, 9, 11, 12) and
[project/README.md](../project/README.md). Owner of the console is C.

### Officer provisioning

Login is done (see above). **There is no officer sign-up**: public Supabase signups are disabled and
`POST /auth/signup` creates travellers only. Officer and admin provisioning (setting `app_metadata.role` and
creating the `profiles` row) is not implemented and needs an agreed process with B and D; until then use the
manual SQL above.

### Open decisions

- Landing-page copy is still the traveller wording ("Report an incident", "Who it is for"). It has no buttons;
  the header's "Log in" is the only entry point. The text needs an officer-oriented rewrite.
- **The Sinhala and Tamil console and officer login strings need review by native speakers.** They were
  machine-written, as were the translations of the sample case text (`src/services/authority/fixtureTranslations.ts`).
- The backend does not yet generate case summaries and evidence notes in the viewer's language, so in API mode its
  text appears as sent.
- ARCHITECTURE section 10 says officers pick a language in their profile; today the header switcher stores it in
  this browser only.
- The meaning of "confirm" and "dismiss" for map evidence is not defined, so the UI makes no claim about it.
- The tracking page (`GET /track/{token}`, contact view) is in the architecture diagram, owned by A. The
  earlier web repository has one (`SharedEmergencyLocationPage`); decide whether it belongs here.
