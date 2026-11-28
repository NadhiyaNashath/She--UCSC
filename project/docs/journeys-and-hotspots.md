# Journeys, sharing and hotspots (owner A)

How the journey planner, live journey, location sharing, hotspot clustering and the Route Risk agent work in the agentic architecture, and why. Ported from the previous `safety_map` and `journeys` modules (GitReset-SafeAI/backend, frontend-mobile, frontend-web); user-facing behaviour is the same, the plumbing follows [ARCHITECTURE.md](../ARCHITECTURE.md).

## 1. What changed from the previous implementation

| Previous | Now | Why |
|---|---|---|
| `/api/v1/safety-map/*`, `/api/v1/journeys` | Architecture routes: `/journeys/*`, `/share-sessions`, `/track/{token}`, `/hotspots` | Section 12 API surface |
| `{latitude, longitude}` | Shared `Coordinates` `{lat, lng}` | Shared schema |
| `walking` / `driving` | `walk` / `drive` (country `enabled_travel_modes`) | Country config |
| `not_sure` time | `unknown` (same as `reports.time_period`) | One vocabulary |
| Raw report points, eps 150 m, radius ≥150 m | ~1 km coarsened cell centres, eps 1,100 m, radius ≥500 m | Rule 8.2: only coarse locations reach clustering |
| Category/severity/confidence from `incident_ai_analyses` | Optional; null until `report_analysis` exists | New reporting tables have no analysis yet |
| In-process journey store, owner key header | Supabase tables (migration 012) + signed-in owner; memory store only in dev/test | Stateless API, Supabase auth |
| Share link shows the journey for up to 2 h | Journey time + 60 min, max 240 | Section 12 gives a 30-minute default, which can end before the journey does |
| Web tracking page | Backend-served page at `/t/{token}` | Contacts need no app or account |
| Deterministic reasoning only | + Route Risk agent draft, audited by Integrity, in the background | Section 6.5 route graph |

## 2. Hotspots (`app/modules/hotspots`)

**Input.** `public.hotspot_eligible_reports` (migration 004) when Supabase is configured. The view owns eligibility (received, not withdrawn, `coarse_point` only). District-only reports are never in it and are never turned into points. Without Supabase, `APP_ENV=dev|test` serves a **fictional** fixture (`fixtures/synthetic_eligible_reports.json`, built by `scripts/generate_synthetic_hotspot_fixture.py` from the old synthetic set through the real `coarsen` tool) and labels the response `data_source: "synthetic"`. Production without Supabase returns 503, never fixture data.

**DBSCAN** (`clustering.py`), haversine metric:

| Constant | Value | Reason |
|---|---|---|
| `min_samples` | 3 | Same as the publication floor, so an area too small to publish is never formed |
| `CLUSTER_EPS_M` | 1,100 m | Joins edge-adjacent 1 km cells (~1,000 m) but never diagonal ones (~1,414 m), so an area cannot snake across a city |
| `MIN_HOTSPOT_RADIUS_M` | 500 m | Half a cell: the data cannot say where inside a cell a report was |
| `MAX_AREA_RADIUS_M` | 1,500 m | A few stray reports in neighbouring cells can chain onto a busy one and stretch its circle across a district. A wider area is redrawn as one circle per cell with 3+ reports, and the rest are withheld; with no such cell it stays whole, so a thin pattern along a road is not lost |
| Centre rounding | 3 decimals | On top of grid quantisation |
| Weight | severity × confidence × 0.5^(age/30 d) | Neutral (0.5) until analysis exists; confidence discounts, never deletes |

Withheld places (distinct cells whose reports formed no area) are counted in `suppressed_area_count` and returned to the app. The app no longer shows the number; its "About the map" pop-up says a blank space doesn't mean safety, as some places have few reports or none. No areas means `evidence_level: "insufficient"`, never "low".

`GET /hotspots?country=lk&time_period=night&window_days=30[&bbox=min_lng,min_lat,max_lng,max_lat]`. With no `bbox` the whole country is clustered. This fixes the old bug where zooming in made areas shrink or vanish. Area names come from Photon reverse geocoding at district/city level only, best effort.

**Contract to journeys.** Modules cannot import each other, so hotspots publishes `HotspotArea` (`app/shared/schemas/hotspots.py`, an additive shared file that needs all-owner agreement), and `main.py` injects `hotspots.service.hotspot_areas` as `app.state.hotspot_source`.

**Classified reports only.** The map uses a report only once Incident Analysis has completed it (`report_analyses`), and never when its case was dismissed. Open review cases and Integrity's duplicate flags do not exclude a report yet.

**Area names** are looked up in the background and cached; a map request waits at most one second for them, and after a failed lookup the geocoder is left alone for 5 minutes. Areas are shown without a name meanwhile.

**Precomputed areas.** `app/modules/hotspots/job.py` clusters each country every 15 minutes, and within a minute of a report being withdrawn or deleted (`hotspot_invalidate` events in `report_outbox`, which it then marks delivered). Areas are stored by geohash cell and region (migration `014_hotspot_areas.sql`). The API serves the stored snapshot only while it is current: if the tables are missing, the job is behind, a withdrawal is pending, or a different window or region is asked for, it clusters live as before. One refresh by hand: `python -m app.modules.hotspots.job`.

## 3. Journey planner (`app/modules/journeys`)

`POST /journeys/search-places` proxies Photon, bounded by the country record's bounding box (no hard-coded Sri Lanka box).

`POST /journeys/routes` with `{from, to, mode, time_period, extra_time}` (`extra_time`: `default`, `more` or `any`; see Extra time below):

1. Read published areas around the journey (±0.03°). If they cannot be read, routes are still compared on time and `hotspot_data_available: false` says so.
2. Up to 6 OSRM candidates (alternatives, then side waypoints), keeping only ones on materially different streets (less than 80 % shared path). OSRM unreachable means bent lines with `uses_street_network: false`.
3. If every candidate within the extra time enters an avoidable area, search for a clear detour (perpendicular waypoints, widening berth, both sides).
4. Score: 25 m resampling, Gaussian kernel (σ = max(120 m, radius/2)) weighted by intensity × confidence, plus areas entered.
5. **Decisions use avoidable exposure only.** An area around the start or destination is crossed by every route, so it is stated (`origin_in_reported_area`) but cannot drive the choice. "Lowest reported exposure" ranks by avoidable areas entered, then score, then time.
6. **Shown** (at most 4): the fastest; routes within 5 minutes of it; and longer ones only when they pass fewer areas than every quicker route shown. **Allowed** (what may be chosen): the fewest avoidable areas, within 5 minutes of the quickest such route; when that is no area, only the quickest. `recommended_route_id` is the quickest allowed route when it is not the fastest; `lowest_exposure_route_id` is always named; `clear_route_id` is the recommendation when it enters no avoidable area.
7. Deterministic reasoning: stable `reason_codes` (the app no longer lists them) and an English `reasoning` sentence that passes the wording rule.

**Extra time.** A share of the fastest route, within a floor and ceiling per mode (`EXTRA_TIME_LIMITS` in `routing.py`; starting values to adjust from real trips):

| Choice | Share | Walking | Driving |
|---|---|---|---|
| Default | 30 % | 5–15 min | 5–10 min |
| More | 60 % | 10–30 min | 10–20 min |
| Any | none | no limit | no limit |

Driving routes more than 50 % longer in distance than the fastest also need Any. The response carries this trip's minutes (`extra_time_limits`) and, when a route passing fewer areas is beyond the choice, `hidden_route` (its extra minutes and the choice that shows it), which the app offers in a tile under the map, beside the time of day. The app has no up-front choice: a longer limit is offered only when it would change something, with its real cost, and the same tile then leads back to shorter routes. Every new comparison starts at Default. A change of the time filter compares again after 800 ms of rest, and an answer already received is reused for 10 minutes, which spares the model's allowance.

Timing: drive uses OSRM duration; walk uses distance ÷ 1.35 m/s, because the public OSRM has only the car profile (`pedestrian_profile_available: false` unless `OSRM_FOOT_PROFILE_AVAILABLE=true` on a self-hosted foot profile).

## 4. Route agents: Route Risk, audited by Integrity

The route graph (`build_route_graph`) runs as a background job (`jobs.run_route_advice`) after the routes response is sent, never inside the request. It follows proposal 6.2:

```
routing tool output (times, distances, exposure facts)  ||  Integrity: corridor evidence assessment
  -> Route Risk drafts in the viewer's language, with that uncertainty and the traveller's extra-time choice
  -> Integrity audits the draft (structured verdict)
  -> rejected? Route Risk revises once on Integrity's message -> re-audit
  -> still rejected? fixed template from tool output, in the viewer's language
```

**Case record (proposal 5.2).** The journeys module adds two orchestrator-owned sections to the case: `route_context` (mode, time of day, `extra_time`, language, how many areas sit around the start or destination) and `route_corridor` (per nearby area: report count, weight, avoidable). Neither carries coordinates or identity.

- **Integrity, corridor assessment** (`reasoning.assess_corridor`, run in parallel with the routing step): insufficient (no published area), limited (few or low-confidence reports) or sufficient (an area of 6+ reports at weight 0.6+). The orchestrator copies it to `case.evidence_quality`.
- **Route Risk** chooses among the allowed routes and says why. Per route it reads: time and extra minutes, distance, areas passed, distance inside them and how much less that is than the fastest route, reports behind them, the newest report's age, peak report times, and incident categories and concerns; plus mode, time of day, extra-time choice and evidence quality. Aggregates only. It drafts deterministically by default; with `ROUTE_ADVICE_LLM_ENABLED=true` and `GROQ_API_KEY`, a Groq-hosted model drafts and picks.
- **Integrity, draft audit** (`reasoning.audit_route_advice`, deterministic, in the viewer's language) rejects drafts that claim safety or omit the approved phrase, exceed the length limit, name a route that was not compared, quote a count or number the tool output does not support, pick a slower route without saying how many extra minutes it takes (the app shows the picked route's extra minutes, distance saved near reports and areas passed beside the advice, from tool output, so the advice gives the reason only), misstate in English the picked route's extra minutes or distance saved, or say it avoids areas it passes (`wrong_claim`), or present an all-zero comparison without "not enough data". A rejection is the proposal's structured message: `{"verdict": "reject", "reasons": ["unsafe_claim"], "required": "use 'lowest reported exposure' ..."}`. With `ROUTE_AUDIT_LLM_ENABLED=true`, a model faithfulness check runs after the rules pass; it can only reject, and no answer counts as a rejection.
- **Revision.** Route Risk reads the message: the model is told the reasons and what is required; the deterministic path drops to the plainest supported statement.
- **Reuse.** Approved advice is remembered in the API process for an hour. A trip with the same rounded facts, language and situation gets it without a model call, after passing the deterministic audit against the new figures.
- **Languages.** Advice is drafted and audited in en, si or ta (`language` on `POST /journeys/routes`; the app sends the language on screen). The approved phrase, the forbidden safety terms and every advice sentence per language are in `app/shared/locales/*.json`. English "safe" is rejected in every language.
- **Trace.** Every agent message (sender, receiver, content, time, latency) is stored with the advice record (`route_advice.trace`) for the trace viewer and evaluation. It never reaches the traveller.
- The app polls `GET /journeys/routes/{case_id}/advice` and shows the result apart from the tool reasoning, labelled **AI estimate**, with `evidence_quality`. `source: "template"` means the audit did not pass.

**Other owners' files touched for this (additive; defaults keep their behaviour):** D's `shared/schemas/case_record.py` and `agent_message.py` (new optional fields), the shared `hotspots.py` contract (report age and peak time) and `shared/locales/*.json` (route keys); C's `orchestrator/graphs.py` (route graph only) and `rules.py` (optional language); B's `integrity/agent.py` (route branch only; report audits unchanged) and `prompts.py`.

## 5. Live journey and sharing

**What is saved, and for how long.** Following a route happens on the phone. The app saves a journey on the server only when sharing starts, and Stop sharing or End journey deletes the journey, its link and the position at once. A link lasts the journey's expected time plus `SHARE_BUFFER_MINUTES` (60), up to `SHARE_MAX_MINUTES` (240). The cleanup (every `JOURNEY_PURGE_MINUTES`) deletes expired links and journeys left without one. Route advice records, which hold no coordinates or account id, are kept for the proposal's traces.

**Arrival.** Within 30 m, from a fix accurate to 30 m, the journey is marked arrived and the traveller is asked to confirm (`POST /journeys/{id}/arrival`). Until then the link shows "at the destination, not confirmed" with the position, suggests a call after 3 minutes, and stops after an hour. Confirming deletes the position and shows "confirmed arrived" for 30 minutes. "Keep sharing" restores the link's lifetime; the app then sends `detect_arrival: false`. The tracking page also warns when no new position has come for 2 minutes.

**On the phone.** The app asks "You've arrived. Stop sharing?", vibrates again after 3 minutes, and stops sharing after an hour without claiming an arrival. If End journey or Stop sharing cannot reach the server, the app says the link is still on. The journey in progress is kept in encrypted device storage, so after the app is closed it offers Resume, Stop sharing or End. While sharing, the screen is kept awake and a fresh position is sent at least every minute. Nothing is sent while the app is closed or in the background.

| Endpoint | Who | What |
|---|---|---|
| `POST /journeys/start` | signed-in traveller | Records the planned route, destination and ETA. Auto-ends after `JOURNEY_MAX_HOURS` (6) |
| `POST /journeys/{id}/location` | owner | Stores the position **only while a share is live**; detects arrival (30 m, accurate to 30 m) |
| `POST /journeys/{id}/arrival` | owner | Confirms arrival, or keeps sharing |
| `POST /journeys/{id}/stop` | owner | Ends the journey, revokes shares, **deletes** the shared position |
| `POST /share-sessions` | owner | New tokenised link (replaces any previous one). Journey time + 60 min, max 240, never beyond the journey |
| `POST /share-sessions/{id}/stop` | owner | Stops sharing without ending the journey |
| `GET /track/{token}` | link holder | Status, route, destination label, latest position and accuracy, expiry. No account or report data |
| `GET /t/{token}` | link holder | Static tracking page that polls `/track/{token}` every 5 s: full-screen map with the travelled part marked, and a card with the state, progress, an estimated time left (only while positions are current), warnings and expiry |

Privacy rules held in code: 256-bit tokens stored only as SHA-256; only the latest shared position is kept (one `share_points` row), never a track log; unknown, expired and stopped tokens give the identical 404; `/track` and `/t` send `no-store`, `no-referrer`, `noindex`, and the page has a nonce CSP with no token embedded server side; another traveller's journey answers 404, like a missing one.

**Country config.** `GET /journeys/config?country=lk` returns the country record's map bounds, default centre and zoom, enabled travel modes and languages. The mobile Safety Map reads it at start-up for its start view and Walk/Drive choices (a single enabled mode hides the toggle), so another country is a config row, not a code change.

**The rules narrow, the agent recommends.** Reported exposure comes first, and only `allowed` routes (step 6 of section 3) may be chosen. The quickest allowed route is the rules' default. With `ROUTE_ADVICE_LLM_ENABLED=true` and `GROQ_API_KEY`, Route Risk's model picks one allowed route and gives its reason; it may prefer a few extra minutes that clearly cut the distance or reports passed. Integrity rejects a pick outside the allowed set (`pick_not_allowed`) or advice recommending any other route. If the model is off, fails or its draft is rejected twice, no advice is shown (`unavailable`) and the app keeps the rules' suggested route. The fixed rule-written template that proposal 6.2 asks for as the fallback is commented out for now (`RULE-BASED ADVICE` in `jobs.py`). `GET /journeys/routes/{case_id}/advice` returns `recommended_route_id` and `picked_by` (`ai` or `rules`), and the app marks that route and says when no AI was used.

The model client waits once when Groq answers "rate limited" with 10 seconds or less to wait. On the free tier (8,000 tokens a minute for `openai/gpt-oss-20b`) that covers about two or three comparisons a minute; beyond it advice is unavailable.

**Retention and expiry.** The app can fetch an advice for one hour. The row, with its case record and trace, is kept `ROUTE_TRACE_RETENTION_DAYS` (30). The API deletes expired positions, journeys and advice every `JOURNEY_PURGE_MINUTES` (5).

**Own routing server.** `infra/osrm` builds a Sri Lanka car and foot OSRM (`./prepare.sh`, then `docker compose up -d`); point the app at it with `OSRM_REGIONS={"lk": {"drive": "http://localhost:5000", "walk": "http://localhost:5001"}}`. The instance is chosen by the country record's `routing_region`. Not yet built or run.

**Place search** uses Photon, not Nominatim: the public Nominatim service does not permit search-as-you-type. Photon returns names in English or the local default only.

**Replay.** The route job stores the whole case record beside the advice (`route_advice.case_record`, migration `013_route_advice_case_record.sql`). A recorded journey can be replayed through one agent, with the orchestrator's own boundary checks and nothing written back:

```
python -m app.modules.journeys.replay <case_id> integrity_corridor | route_risk | integrity_audit
```

Replay works while the advice row is kept (until it expires).

**Storage.** `app/db/migrations/012_journeys_sharing.sql` was applied to the project database as 007; it needs owner B's review. `SupabaseJourneyStore` is written against it. In `APP_ENV=dev|test` without Supabase, an in-process store is used (lost on restart, single worker only).

## 6. Mobile (`frontend/src/features/safety`)

| File | Role |
|---|---|
| `screens/SafetyMapScreen.tsx` | Composition |
| `components/JourneyPlanner.tsx`, `PlaceSearchField.tsx` | From/To search (debounced; "search unavailable" distinct from "no results"), walk/drive |
| `components/TripOptions.tsx` | Under the map: time of day (chosen from a sheet) and, when it matters, the longer route |
| `components/RouteTray.tsx`, `RouteCarousel.tsx` | Route cards fixed at the foot of the screen (Suggested badge); during a journey they are tucked under the live card, shown by dragging it up (`JourneyDock.tsx`) |
| `components/RouteComparisonCard.tsx` | Three-way "no recommendation" notice, area and geometry notes, AI advice panel |
| `components/SafetyMapCanvas.tsx` | Areas, labels, routes, **moving position dot** with accuracy ring, camera follow, opens framed on areas |
| `components/JourneyPanel.tsx`, `hooks/useLiveJourney.ts` | Start/end, time and distance left, "you are in a reported area", share to the primary emergency contact (SMS draft) or the share sheet, stop sharing, arrival question, resume after the app was closed |
| `storage/journeyMemory.ts` | The journey in progress, encrypted on the device |
| `hooks/useRouteAdvice.ts` | Polls advice (capped at ~1 minute) |

Interface decisions kept from before: the time filter defaults to the current period; map taps never change the planned journey; colour never carries meaning alone; unknown category codes degrade to a neutral label. New: the position is sent only while sharing, at most every 10 s; the route and destination freeze at start; mock mode runs the moving dot offline but says sharing needs the backend rather than faking a link.

## 7. Configuration

Names are in `.env.example`: `OSRM_BASE_URL`, `OSRM_FOOT_PROFILE_AVAILABLE`, `OSRM_TIMEOUT_SECONDS`, `PHOTON_BASE_URL`, `PHOTON_TIMEOUT_SECONDS`, `TRACKING_PAGE_BASE_URL` (public origin for links; empty uses the request origin, fine on a LAN), `JOURNEY_PURGE_MINUTES`, `ROUTE_TRACE_RETENTION_DAYS`, `OSRM_REGIONS`, `JOURNEY_STORE` (`memory` keeps journeys in-process in dev even with Supabase configured, until migration 012 is applied), `SHARE_BUFFER_MINUTES`, `SHARE_MAX_MINUTES`, `JOURNEY_MAX_HOURS`, `ROUTE_ADVICE_LLM_ENABLED`, `ROUTE_ADVICE_MODEL`, `ROUTE_AUDIT_LLM_ENABLED`, `HOTSPOT_AREA_NAMES_ENABLED`.

## 8. Known limits

1. Migrations 012-014 are applied (as 007-009, their numbers before a renumbering), but saving a journey and share through `SupabaseJourneyStore` has not been tested end to end. The `hotspot_eligible_reports` read has been run against it.
2. Public OSRM and Photon are demo services (rate-limited, no foot profile). Production needs the self-hosted OSRM in `infra/osrm`.
3. Integrity duplicate/spam flags and open review cases are not yet applied to hotspot eligibility.
4. Every received report with a coarse point counts towards hotspots; there is no verification status yet, so "only verified reports" cannot be enforced. Live location is sent only while the app is open.
5. Route advice runs on FastAPI `BackgroundTasks` directly, because `core.db.enqueue_job` only accepts the `report_analysis` stub today.
6. New Sinhala/Tamil strings (mobile reasons, sharing, tracking page, route advice phrases in `shared/locales`) need fluent review.
7. Hotspots reflect reporting, not danger. Absence of reports is absence of evidence.
