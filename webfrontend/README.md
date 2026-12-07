# SafeStep Web

The web side of SafeStep, for authorities: the **officer console** and its public **landing page**. Travellers use the
mobile app in [`../frontend`](../frontend); the web is not a traveller product in this repository.

React 19, Vite, TypeScript, Tailwind CSS 4, react-i18next (English, Sinhala, Tamil).

## Status

| Part | State |
| --- | --- |
| Landing page (`/`) | Done; the text still needs rewriting for officers (see Open decisions) |
| Officer login (`/login`) | Done: Supabase Auth, officer role only, confirmed with `GET /auth/me` |
| Console: case queue and case detail (`/console/cases`) | Done. Real data by default (`api` mode, the [authority API](../project/docs/authority-api.md)); `mock` shows fictional sample cases |
| Console: hotspot map (`/console/map`) | Done, as above. In `api` mode it shows the same published areas as the mobile Safety Map |
| Recurring incidents (`/console/patterns`) | Officers review grouped events in their jurisdiction and can confirm a pattern for an area warning. [Setup and manual test](../project/docs/recurring-incidents.md) |
| Console: actions with reasons, action log (`/console/actions`) | Done. Stored in `api` mode once migration 015 is applied; kept in memory in sample mode |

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
   -- Only for API mode, after migration 015 is applied: the regions this officer may see.
   insert into public.officer_jurisdictions (officer_id, country, region)
     select id, 'lk', 'western' from auth.users where email = 'officer@example.com';
   ```

   Never use real officer details. Log in at http://localhost:5173/login; you should land on `/console`.
   A traveller account from the mobile app is rejected.

Browser variables are public: never put a secret or service-role key in them.

## Authority console

| Screen | What it does |
| --- | --- |
| Area switch | "My area" or "All of Sri Lanka" on the queue (starts with "My area") and the map (starts with the whole country). Outside the officer's own regions everything is read-only outside the officer's own regions: those cases are badged "Outside your area", offer no decisions and never show the reporter's contact details. The action log always shows the officer's own area |
| Case queue | Filters (needs review, waiting, closed, all). High priority first, then higher severity, then unknown, so unknown is never treated as low; then longest waiting. Cases are named by the reference code the reporter was given. A case whose analysis did not finish carries an "Analysis did not finish" badge |
| Case detail | Why it was sent to a person (one line) and any warning signs, the AI summary labelled as an estimate (or, when the analysis failed, guidance on judging the case without one: see below), incident type, severity, confidence band, missing details, who it happened to, approximate area in words ("Western Province, within about 1 km", with "Show on map"), time, reporter identity only under consent, earlier actions on the case |
| Actions with reasons | Confirm, dismiss or request more information. A non-blank reason (max 1000 characters) is required, with a review step before recording. Never retried automatically; after an uncertain failure the officer is told to check the log |
| Hotspot map | Starts with the whole country: one navy bubble per province showing its number of cases sent to a person, with the same list beside the map ("My area" narrows it to the officer's own provinces). Selecting a province zooms in to its cases as pins at their ~1 km cells, over the shaded report areas travellers see on the mobile Safety Map. Selecting a pin lists its cases; selecting a case opens it beside the map with the decision form in the officer's own area, read-only elsewhere. A breadcrumb and the browser's Back button go back up a level |
| Action log | When, who, case, action and why. No edit or delete. Rows stack on phones |

**What the numbers are.** The only numbers on the map are cases sent to a person: a province bubble counts all of the
province's cases (district-only ones too), a pin counts the cases in its ~1 km cell. Report areas are shaded without a
number; selecting one shows its report count over the last 30 days, its most common incident types and the cases inside
it. The console never shows grid cell IDs: a case's area reads "Western Province, within about 1 km". The open level is
in the address (`?region=&pin=&case=` or `?region=&area=`).

Cases are named by their reference code (the code the reporter was given in the app); links use the case ID.

**Cases whose analysis did not finish.** When the analysis stops part-way, the report still reaches an officer with
reason "analysis did not finish" and no summary, incident type, severity or warning signs. The console never shows
report text, so the case detail tells the officer to judge it from its area, time and priority; to use "Request more
information" to learn more (the reporter's app then shows "More information requested"); not to dismiss it unreviewed;
and to tell the technical team if many arrive in a short time. If the worker had already found a serious warning sign
or a high severity before it stopped, the case arrives as High priority (migration 016) and the detail says to treat
it as urgently as any other High priority case.

A confirmed or dismissed sample case offers no further actions. Whether a decided case can be reopened is not agreed.

### Data modes

`VITE_DATA_MODE` works like the mobile app's `EXPO_PUBLIC_DATA_MODE`. It is `api` (real data) unless set to `mock`.
Login is always real, and `api` mode never falls back to sample data: an officer must never act on a fictional case,
and a backend outage must show as an error rather than be hidden. Any other value stops the app at start-up.

| Mode | Behaviour |
| --- | --- |
| `api` (default) | Real cases from the backend. Calls `/authority/*` with the officer token. Lists load 100 at a time with the backend's cursor, up to 500 items, and say when there are more. Each recorded action carries an `Idempotency-Key`, reused if the officer presses Record again after a failure, so it cannot be logged twice. Needs migration 015 and an officer jurisdiction (see Run it); without one the console says the account has no area |
| `mock` | For development without a backend. Fictional sample cases, areas and log entries. The sample officer's own area is the Western, Central, Southern and North Western provinces; the northern and eastern samples appear only under "All of Sri Lanka". There is no on-screen banner: sample IDs start with `SAMPLE-` or `sample-`, and recording an action says nothing was saved. Actions live in memory and are lost on logout, reload or leaving the console |

Both modes read the map region and district names from `GET /config/country/{code}`, so the backend must be running.

### Languages

The console is in English, Sinhala and Tamil. `src/test/translations.test.tsx` fails if a string is missing in one
language, if placeholders differ, or if English appears on the console pages it renders in Sinhala or Tamil.

- **Adding a string:** add the key to all three language files. Keep errors in state as keys, not translated text,
  so they follow the language switcher.
- **Adding a country:** add its name under `countries` in each `console.json` (otherwise the configured name shows).
- **Dates:** Chrome has no Sinhala date data, so `dateFormats.ts` writes numeric dates when a browser lacks the
  language.
- **Not translated:** the SafeStep name, reference codes, record IDs, people’s names, text an officer typed, the
  OpenStreetMap credit and the place names drawn on the map tiles.

Code: screens in `src/features/authority/`, data in `src/services/authority/` (`index.ts` picks the source, `types.ts`
holds the UI models, `apiSource.ts` mirrors the backend schemas). The UI models are **provisional**, not an agreed
API contract. `apiSource.ts` drops every field it does not list, so unexpected report text, identity or coordinates
cannot reach the screen.

The map uses Leaflet with OpenStreetMap tiles, set in `src/config/maps.ts`. Tile requests reveal which area is being
viewed to the tile provider; no case data is sent. Review the
[OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/) or change provider before deployment.

### Backend

The API contract, its privacy rules and open questions are in
[project/docs/authority-api.md](../project/docs/authority-api.md). `apiSource.ts` mirrors it with zod and drops every
field it does not list. The vocabulary (statuses, incident types, severities, red flags, reasons) is the incident-analysis
worker's, the same one the mobile app's reports produce. In API mode cases appear as soon as the worker escalates a
report in the officer's regions.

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
- The incident analysis writes an English summary only, so in API mode the Sinhala and Tamil console shows the
  English summary with a note saying so. Sample cases have Sinhala and Tamil summaries for review.
- ARCHITECTURE section 10 says officers pick a language in their profile; today the header switcher stores it in
  this browser only.
- The meaning of "confirm" and "dismiss" for map evidence is not defined, so the UI makes no claim about it.
