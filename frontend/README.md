# SafeStep — Mobile App

**SafeStep** is an AI-assisted safety-reporting and safety-awareness platform for girls and women who travel alone in Sri Lanka. This is the **companion mobile app** (iOS and Android, built with Expo and React Native). It brings the same ideas as the web platform to a phone: report an incident in your own language, see where incidents have been reported, plan a safer journey, and reach someone you trust with one tap.

> Built for **Hack for Humanity — Best Social Impact Web Platform** (Hacktoberfest Hack Day Colombo, organised by AI Collective Colombo with MLH). **The web platform is the main submission; this mobile app is an additional component.** The repository history starts on 24 October 2026, the day of the hackathon.

| Repository | Role |
| --- | --- |
| [frontend-web](https://github.com/GitReset-SafeAI/frontend-web) | **The main product:** responsive web platform (React + Vite) |
| [backend](https://github.com/GitReset-SafeAI/backend) | FastAPI service, AI pipeline, Supabase schema |
| **[frontend-mobile](https://github.com/GitReset-SafeAI/frontend-mobile)** (this repo) | Companion mobile app (Expo / React Native) |

## The problem

It is hard to know whether an unfamiliar road, bus stop or public place is safe for a woman travelling alone. Information about harassment is scattered across social media and private chats, most incidents are never reported, and many people write in Sinhala, Tamil or "Singlish" (Sinhala typed in English letters), which generic tools handle poorly. Recurring patterns stay hidden, and travellers cannot make informed choices.

## The solution

1. **Report** an incident by typing (or by voice in demo mode), in English, Sinhala, Tamil or a mix. Only the description is required.
2. **AI analysis** classifies the report: incident type, provisional severity, confidence and missing details. It is always shown as an estimate, separate from the user's own words.
3. **See what has been reported** on the Safety Map: aggregated, privacy-protected areas, never individual reports or exact locations.
4. **Plan a journey.** Compare routes by how many reported areas they pass through, including a route that avoids every reported area and what it costs in time.
5. **SOS.** Choose an emergency contact, then open your phone's dialer or an SMS draft with a link to your shared location.

SafeStep does not track people and never claims that a place or route is safe.

## Features

Status reflects the code in this repository.

| Feature | Status |
| --- | --- |
| Four tabs: Home (SOS), Report, Safety Map, Account; an SOS pill in every header | Implemented |
| SOS: select a contact, call, or prepare an SMS with a 30-minute tracking link | Implemented. Live location sharing requires a real account and the backend |
| Account: up to 5 emergency contacts (name, Sri Lankan phone number, optional relationship), make primary, edit, remove, call, log out | Stored privately on the backend in API mode; unavailable in mock data mode |
| Account → My reports: own report history, prepared text, reference, submission date, status badge, saved severity, refresh and pagination | Connected in API mode after migration 011; clearly labelled samples in mock mode |
| Traveller signup and login | Signup through FastAPI, login directly through Supabase; persistent native session, traveller role required; no demo or guest entry |
| Report flow: Describe, When & where (approximate location or district), Details, Review, Result | Implemented |
| Voice input with transcript confirmation | **Demo:** records no audio and returns a sample transcript |
| AI estimate of a report (category, severity, confidence, extracted details, what is missing) | **Mock:** keyword-based, labelled as demo in the UI |
| Safety Map with reported areas, report counts, issue types, time-of-day filter (defaults to the current period), evidence notice | Implemented; live backend data in API mode, sample data in mock mode |
| Journey planner: place search, walking or driving, route comparison, recommended / lowest-exposure / clear route | Implemented; live backend in API mode, synthetic routes in mock mode |
| English, සිංහල and தமிழ் interface, including the map's strings (a test fails if a string is missing in any language) | Implemented |
| Accessibility: large touch targets, status never by colour alone, screen-reader labels | Implemented |
| Live journey with a moving map dot, and sharing a tokenised tracking link with an emergency contact (SMS draft or share sheet) | Implemented; sharing needs API mode and the backend |
| Route reasoning in the viewer's language, plus Route Risk agent advice labelled as an AI estimate | Implemented; agent advice needs API mode |

## Approved reporting replacement (plan only)

The existing reporting flow/adapters below predate the approved contract. [Mobile reporting contract mirror](docs/reporting-contract-mobile.md) maps the new Zod schemas, ten API operations, keep/change/remove/add analysis, existing files and build order. No reporting code changes are delivered by these documentation steps. The new design replaces direct legacy submission with synchronous prepare -> redacted-source/English review -> idempotent create, then optional additions/follow-ups and owner consent/withdraw/delete actions. Text sends no language; voice sends a changeable si/ta/en hint. Stored language is separate from interface locale.

Groq Whisper whisper-large-v3 and Groq-hosted faithful translation are the sole Phase 1 providers. Real voice/model-bound text requires project-owner confirmation of Groq organization/feature Zero Data Retention for audio and text inference; until confirmed use fictional voices and already-redacted fictional text only. Edit/confirm before redaction/translation, compare redacted source beside English labelled Machine translated, and preserve placeholders/hedges. Sinhala/Tamil and mixed-language quality remains unverified. The demo recorder does not establish memory-only PCM support: verify the native/Expo Go path before enabling real voice; never fall back to disk recording. Capture at most 55 seconds/10 MB in memory, upload once, backend wraps WAV in memory, no audio files/logs/retries.

Server reports hold only redacted source/English and coarse context, no user ID/hash. Ownership HMAC and current-consent identity links stay in separate private backend tables, never officer ownership joins. Coordinates are transient prepare input only, never create fields or durable mobile data. No report text/coordinates in logs or validation errors; the mandatory future backend app-wide safe-validation gate comes before endpoint enablement. Native drafts currently remain in memory; planned offline drafts may contain her own unredacted text only encrypted and account-bound, cleared on confirmed submit/logout/Start over, no audio/raw coordinates/backups/sync. An unlocked signed-in phone can expose the draft. Provider credentials/REPORT_OWNER_PEPPER are backend-only and never EXPO_PUBLIC variables. The Android Google Maps build key is unrelated to speech/translation and remains necessary for the existing map configuration.

## AI usage

The mobile app does not run AI models on the device. AI features are provided by the [backend](https://github.com/GitReset-SafeAI/backend), and the app shows their results.

| Feature | Where the AI runs | In this app |
| --- | --- | --- |
| Incident classification, severity and translation | Backend: `openai/gpt-oss-20b` (open-weight) via Groq | **Not connected yet.** The result screen uses keyword-based mock results, labelled as demo |
| Voice transcription | Planned backend: Groq Whisper `whisper-large-v3` | **Not connected yet.** Demo transcript |
| Reported-area (hotspot) detection | Backend: DBSCAN clustering of AI-analysed reports | **Connected** in API mode |
| Safer-route comparison | Backend: proximity of each route to reported areas | **Connected** in API mode |

AI output is decision support, not a verdict. It is shown separately from the user's own words, always labelled an estimate, and "unknown" is never shown as "low". Areas with few reports are shown as "not enough data", never as safe, and a recommended route is never described as guaranteed safe.

## Technology stack

| Layer | Technology |
| --- | --- |
| App | Expo SDK 58, React Native 0.88, React 19, TypeScript |
| Navigation and UI | React Navigation (bottom tabs and native stack), React Native Paper |
| Data and validation | TanStack Query, Zod (responses validated), a typed fetch client with timeouts and cancellation |
| Maps | `react-native-maps` (Apple Maps on iOS, Google Maps on Android), OpenStreetMap-based routes through the backend |
| Device | `expo-location`, `expo-audio`, `expo-secure-store`, `expo-localization`, `expo-network` |
| i18n | i18next, react-i18next (en, si, ta) |
| Tests and checks | Jest (`jest-expo`), React Native Testing Library, ESLint, TypeScript |

## Getting started

Requires Node.js 24 LTS and npm, and Expo Go compatible with SDK 58 (or an SDK 58 development build).

```sh
npm ci
npm start
```

Press `a` for an Android emulator, `i` for an iOS simulator (macOS only), or scan the QR code with a compatible Expo Go. If your Expo Go does not support SDK 58, use a compatible release or a development build; do not downgrade native packages.

**Configure Supabase and FastAPI before using authentication.** The app opens on Auth when signed out, even in mock feature-data mode. Copy `.env.example` to `.env`, fill in the public settings described below, and restart Metro. Web authentication remains blocked; browser session storage was skipped.

### Feature data and authentication

The environment template contains variable names only. All `EXPO_PUBLIC_*` values are bundled into the app. Set the Supabase project URL and public `sb_publishable_` key for the same project as FastAPI, plus a device-reachable backend origin. Never add secret/service-role keys, `NIC_HASH_PEPPER`, passwords or session tokens.

| Mode | `EXPO_PUBLIC_DATA_MODE` | Behaviour |
| --- | --- | --- |
| Mock (default) | `mock` | Synthetic feature data; real Supabase authentication; emergency contacts unavailable |
| API | `api` | Feature adapters call the backend; Supabase authentication stays the same; backend emergency contacts and SOS location sharing |

To use the live map:

```sh
# backend (from project/), listening on the network
uvicorn main:app --host 0.0.0.0 --port 8000

# frontend/.env
EXPO_PUBLIC_DATA_MODE=api
EXPO_PUBLIC_API_BASE_URL=http://<your-computer-LAN-IP>:8000
```

A physical phone cannot reach your computer through `127.0.0.1`; use its LAN address. Set `EXPO_PUBLIC_SUPABASE_URL` and `EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY` too. `EXPO_PUBLIC_API_PREFIX` defaults to empty: no `/api/v1` is added automatically. Leave it empty for this backend. Feature adapters with explicit legacy paths retain those paths and require matching backend contracts; they are not rewritten by auth setup.

`react-native-maps` is a native component, so the map needs a development build (`npx expo run:ios` or `npx expo run:android`) rather than plain Expo Go. Android additionally needs `GOOGLE_MAPS_ANDROID_API_KEY` at build time, restricted by package name and SHA-1 fingerprint; iOS uses Apple Maps and needs no key.

### Signup, login and sessions

Create account accepts optional name (trimmed, up to 60 characters), email, an 8-to-72-character password containing letters and numbers, matching confirmation, and NIC. It sends `POST /auth/signup` with `{name?, email, password, confirm_password, nic}`. FastAPI creates the user with its backend-only Supabase admin credentials and returns `201 {id, email}`. Public Supabase signup must be disabled. Optional name is `user_metadata.display_name`; the backend sets `app_metadata.role` to `traveller`.

The app then logs in directly with Supabase `signInWithPassword`. If automatic login fails, Login opens with email filled and secrets cleared. Normal login also goes directly to Supabase; FastAPI does not implement login or refresh. Signup never calls Supabase `signUp`.

Native sessions persist through the SDK's chunked Expo SecureStore adapter with automatic token refresh and no app-added short session limit. Login, session restoration and SDK events accept only travellers; the backend verifies JWTs and authorization. Local logout returns to Auth and removes private account state. Display name falls back to the full email. Web auth remains blocked.

The app checks NIC format only; backend eligibility does not prove identity. Raw NICs and passwords are not persisted, logged or placed in navigation/query caches. Raw NICs are sent only to FastAPI, which keeps a private keyed hash for duplicate prevention and never sends the number to Supabase or a model. See [mobile authentication](docs/mobile-authentication.md) for the complete contract and storage behavior.

### SOS location sharing

Set these values in `frontend/.env` and restart Expo:

```dotenv
EXPO_PUBLIC_DATA_MODE=api
EXPO_PUBLIC_API_BASE_URL=https://your-backend.example
EXPO_PUBLIC_SUPABASE_URL=https://your-project.supabase.co
EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
# Optional public backend origin for recipients outside your LAN:
EXPO_PUBLIC_APP_URL=https://your-public-backend.example
```

Apply backend migration `007_emergency_location_shares.sql` to the same Supabase
project used for authentication. The backend serves the recipient page at
`/track/emergency/<share-id>` and its public read API; a separate web frontend is
not required. If `EXPO_PUBLIC_APP_URL` is unset, SMS links use the configured API
base URL. When set, it must point to a publicly reachable origin serving this
same backend. Backend base paths and `EXPO_PUBLIC_API_PREFIX` are preserved.
An HTTP LAN address works for native phone testing when both people are on the
same network; use a public HTTPS backend address for recipients elsewhere.

On a physical phone, sign in, add a contact, and tap **SOS** → **Send location**. Grant location access, review the draft in Messages, and press **Send**. If the SMS app drops the body, press and hold the message preview to copy it. Return to SOS to keep updating the location while the app is in the foreground. **Stop sharing location** ends the link. The link expires after 30 minutes.

### Checks

```sh
npm run check        # typecheck, lint and tests
npm run typecheck
npm run lint
npm test
npm run deps:check
npx expo-doctor
```

Tests use no backend. They cover the report flow, SOS, accounts and contacts, phone numbers, service contracts, the API client, the Safety Map (including Tamil), the current-time-period filter, and language parity. Results of the foundation checks and known dependency advisories are in [docs/verification.md](docs/verification.md).

## Project structure

```text
src/
  app/            providers and navigation (root stack, bottom tabs)
  config/         validated public environment, map config
  features/
    emergency/    Home, SOS contact selection, calls, SMS location sharing, SOS pill
    account/      login, account, emergency contacts
    reporting/    report draft, 5 steps, voice modal, district picker
    incident-ai/  AI-estimate summary and category labels
    safety/       map, journey planner, route comparison, time filter
    integrity/    placeholder (not implemented)
  i18n/           locales/{en,si,ta}
  services/       typed contracts, API client and adapters, mocks, query setup
  shared/         theme and tokens, buttons, layouts, hooks
```

Screens use hooks and never import fixtures; `src/services/index.ts` chooses mock or API implementations in one place. See [architecture](docs/architecture.md), [contract decisions](docs/contract-decisions.md) and [contributing](CONTRIBUTING.md).

## Privacy and safety

- Location is requested only when you tap the button, is approximate for reports (about 1 km), and background location is disabled. Background audio is disabled.
- Map data shows only aggregated areas and counts. Individual reports, descriptions and exact locations are never shown.
- Report drafts live in memory and are cleared on completion or account change.
- Native Supabase sessions use SecureStore. Real contacts use the backend; old device demo contacts are not loaded or migrated. Fake accounts and contacts exist only in tests.
- No secrets are in this repository or bundled in the app.
- SOS opens the phone or Messages for the contact you choose. Anyone with an active tracking link can view the latest shared location until you stop sharing or the link expires.
- Use fictional data when testing.

## AI-assisted development disclosure

AI coding assistants, including Claude Code (Anthropic), were used during development, together with the AI services described above in the running product. The team set the requirements and design decisions, and reviewed, tested and can explain the code.

## Third-party software, data and credits

- Expo, React Native, React Navigation, React Native Paper, TanStack Query, Zod, i18next, `react-native-maps`, Jest and React Native Testing Library (all open source; see `package.json`).
- Map data: [OpenStreetMap](https://www.openstreetmap.org/copyright), © OpenStreetMap contributors (ODbL), with routes and place search provided through the backend (OSRM and Photon). Apple Maps on iOS and Google Maps on Android render the base map.
- AI models served by [Groq](https://groq.com) in the backend: `openai/gpt-oss-20b` (Apache 2.0) and `whisper-large-v3` (MIT).
- No real incident data is included; all demo and map sample data is invented.

## Team

Nadhiya Nashath, Sathya Abeytunge, Anuki Wanniarachchi, Ravindi Fernando.

## License

Released under the [MIT License](LICENSE).


Approved reporting-design clarification: district-only reports are non-point reports and count only in district totals; never plot them at an administrative reference, cluster them or score route exposure from them. Only eligible coarse_point reports supply spatial input. District config references are not incident locations; four decimals imply no accuracy. Manual map spot-checking is required before district map display (Colombo/Jaffna cautions are in the backend provenance document). Current frontend/schema implementation still needs alignment; no code changes accompany this documentation note.
