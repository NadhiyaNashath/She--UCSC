# Journeys, sharing and hotspots (owner A)

How the journey planner, live journey, location sharing, hotspot clustering and the Route Risk agent work in the agentic architecture, and why. The structure follows [ARCHITECTURE.md](../ARCHITECTURE.md).

## 1. Hotspots (`app/modules/hotspots`)

**Input.** `public.hotspot_eligible_reports` (migration 004) when Supabase is configured. The view owns eligibility (received, not withdrawn, `coarse_point` only). District-only reports are never in it and are never turned into points. Without Supabase, `APP_ENV=dev|test` serves a **fictional** fixture (`fixtures/synthetic_eligible_reports.json`, built by `scripts/generate_synthetic_hotspot_fixture.py` from a synthetic dataset through the real `coarsen` tool) and labels the response `data_source: "synthetic"`. Production without Supabase returns 503, never fixture data.

**DBSCAN** (`clustering.py`), haversine metric:

| Constant | Value | Reason |
|---|---|---|
| `min_samples` | 3 | Same as the publication floor, so an area too small to publish is never formed |
| `CLUSTER_EPS_M` | 1,100 m | Joins edge-adjacent 1 km cells (~1,000 m) but never diagonal ones (~1,414 m), so an area cannot snake across a city |
| `MIN_HOTSPOT_RADIUS_M` | 500 m | The radius of every area. Half a cell: the data cannot say where inside a cell a report was. A DBSCAN group becomes one circle on each of its cells with 3+ reports, and its other cells are withheld. With no such cell it is one circle on its fullest cell, counting all its reports, so a thin pattern along a road is not lost; some of those reports are in a neighbouring cell outside the circle |
| Centre rounding | 3 decimals | On top of grid quantisation |
| Weight | severity × confidence × 0.5^(age/30 d) | Neutral (0.5) until analysis exists; confidence discounts, never deletes |

Withheld places (distinct cells whose reports formed no area) are counted in `suppressed_area_count` and returned to the app. The app no longer shows the number; its "About the map" pop-up says a blank space doesn't mean safety, as some places have few reports or none. No areas means `evidence_level: "insufficient"`, never "low".

`GET /hotspots?country=lk&time_period=night&window_days=30[&bbox=min_lng,min_lat,max_lng,max_lat]`. With no `bbox` the whole country is clustered. So zooming in cannot make areas shrink or vanish. Area names come from Photon reverse geocoding at district/city level only, best effort.

**Contract to journeys.** Modules cannot import each other, so hotspots publishes `HotspotArea` (`app/shared/schemas/hotspots.py`, an additive shared file that needs all-owner agreement), and `main.py` injects `hotspots.service.hotspot_areas` as `app.state.hotspot_source`.

**Accepted reports only.** The map uses a report once Incident Analysis has completed it (`report_analyses`) and either it needed no review (no `report_cases` row) or the review confirmed it. Cases that are open, in review, waiting for information or dismissed are left out. Reports the anomaly checks flagged, such as a possible duplicate or spam (`report_integrity_checks`, migration 008), are always left out: anomalies are not sent to the authority, so a confirmed case does not clear a flag. Reports classified as `garbage` (gibberish) are left out unless a review confirmed them. A report whose check has not finished or failed carries no flag and is used.

**Area names** are looked up in the background and cached; a map request waits at most one second for them, and after a failed lookup the geocoder is left alone for 5 minutes. Areas are shown without a name meanwhile.

**Precomputed areas.** `app/modules/hotspots/job.py` clusters each country every 15 minutes, and within a minute of a report being withdrawn or deleted (`hotspot_invalidate` events in `report_outbox`, which it then marks delivered). Areas are stored by geohash cell and region (migration `014_hotspot_areas.sql`). Saved areas have a slot of their own for the current area rules (`AREA_RULES_SLOT` in `store.py`, added to the stored number of days, as the tables have no column for it), so a backend still running older rules cannot overwrite them; raise it when the rules change. The API serves the stored snapshot only while it is current: if the tables are missing, the job is behind, a withdrawal is pending or was made since it was saved, or a different window or region is asked for, it clusters live as before. One refresh by hand: `python -m app.modules.hotspots.job`.

## 2. Journey planner (`app/modules/journeys`)

`POST /journeys/search-places` proxies Photon, bounded by the country record's bounding box (no hard-coded Sri Lanka box).

`POST /journeys/routes` with `{from, to, mode, time_period, extra_time}` (`extra_time`: `default`, `more` or `any`; see Extra time below):

1. Read published areas around the journey (±0.03°). If they cannot be read, routes are still compared on time and `hotspot_data_available: false` says so.
2. Up to 6 OSRM candidates (alternatives, then side waypoints), keeping only ones on materially different streets (less than 80 % shared path) and dropping any that go up a side road and back. When fewer than 3 routes would be shown, two more are asked for on streets close to the direct line (`NEARBY_BENDS`). If the country's own router cannot answer, the shared one (`OSRM_BASE_URL`) is asked; if neither can, bent lines with `uses_street_network: false`.
3. If every candidate within the usual extra time enters an avoidable area, ask for ways round the areas on the shortest one: three shapes of waypoints beside each area (up to 3 areas), on both sides, six requests (`DETOUR_SHAPES`). A route going up a side road and back is dropped. A detour is kept, even when it shares most of its streets with another route, if it passes fewer areas or runs at least a third less distance inside them. It need not avoid an area entirely. This search, and the one for nearby streets in step 2, are the same whichever extra time is chosen, so accepting more never loses a shorter way round.
4. Score: 25 m resampling, Gaussian kernel (σ = max(120 m, radius/2)) weighted by intensity × confidence, plus areas entered.
5. **Decisions use avoidable exposure only.** An area around the start or destination is crossed by every route, so it is stated (`origin_in_reported_area`) but cannot drive the choice. "Lowest reported exposure" ranks by avoidable areas entered, then score, then time.
6. **Weighed:** the fastest; routes within 5 minutes of it; and longer ones (within the extra time) only when, against every quicker route weighed, they pass fewer areas, or no more of them while running at least a third less distance inside. **Shown** (at most 4): those; when each of them enters an avoidable area, the quickest route entering none that is near enough (at most 50 % slower than the fastest; driving: also at most 50 % longer in distance), named by `clear_route_id` and labelled as avoiding the areas; then, up to 3 routes in all, others as near, fewest areas first, passing no fewer areas than a weighed route. Neither addition depends on the extra time chosen, and neither is recommended or selected for the traveller. A route passing fewer areas that is still not shown is offered through `hidden_route`. **Allowed** (what may be chosen): every weighed route passing the fewest avoidable areas, so the agent can weigh a longer one against the quickest; when that is no area, only the quickest. `recommended_route_id` is the quickest allowed route when it is not the fastest; `lowest_exposure_route_id` is always named, from everything shown; `clear_route_id` is the recommendation when it enters no avoidable area, or else the longer clear route shown.
7. Deterministic reasoning: stable `reason_codes` (the app no longer lists them) and an English `reasoning` sentence that passes the wording rule.
8. **Police stations along each route** (`help_points.py`): stations within 300 m of the route (`NEAR_ROUTE_M`), in the order they are passed, named in the viewer's language when OpenStreetMap has the name. Up to 30 per route go to the app (`RouteOption.help_points`) and 8 to the route agents (`RouteToolOutput.help_points`, with `police_nearby` counting all). They are places to ask for help, not a measure of risk: they never change which routes are weighed, shown or allowed.
9. **Every route exposed** (`all_routes_exposed`): see below.

**Extra time.** A share of the fastest route, within a floor and ceiling per mode (`EXTRA_TIME_LIMITS` in `routing.py`; starting values to adjust from real trips):

| Choice | Share | Walking | Driving |
|---|---|---|---|
| Default | 30 % | 5–15 min | 5–10 min |
| More | 60 % | 10–30 min | 10–20 min |
| Any | none | no limit | no limit |

Driving routes more than 50 % longer in distance than the fastest also need Any. The response carries this trip's minutes (`extra_time_limits`) and, when a route passing fewer areas is beyond the choice, `hidden_route` (its extra minutes and the choice that shows it), which the app offers in a tile under the map, beside the time of day. The traveller gives the most extra time with the journey (three buttons under the places, each showing its minutes; the usual one to begin with), and every comparison uses it until changed. With routes on screen, another button compares them again. When a longer limit would change something, a tile under the map offers it with its real cost, which also updates that choice; the same place then leads back to shorter routes. A change of the time filter compares again after 800 ms of rest, and an answer already received is reused for 10 minutes, which spares the model's allowance.

**Police station data.** `data/help_points_lk.json` holds 471 police stations (`amenity=police`) taken from the same OpenStreetMap extract the routers use, by `scripts/extract_help_points.py` (needs `pyosmium` only to run; records of the same station within 80 m are merged). © OpenStreetMap contributors, ODbL; the app shows "OpenStreetMap" with each station. It is a snapshot: rerun the script when the map data is refreshed. Shops, clinics and similar places are left out on purpose: under 10 % of them in OpenStreetMap have opening hours, so we cannot say whether one is open.

**Every route exposed (gap 4).** `all_routes_exposed` is true only when every route that may be suggested enters an avoidable reported area, and no route avoiding them is shown or held back for more extra time (`Comparison.all_exposed` in `routing.py`). Areas only around the start or destination do not count, and a clear route needing more extra time keeps its own messages ("A longer route avoids them" and `hidden_route`). Only then, the backend reads the areas for each time of day (morning to late night) and counts the reports in the areas each shown route enters (`RouteOption.reports_by_time`). If any time cannot be read, no counts are sent: a partial picture could point to a time that only looks quieter. A time whose reports are too few to form an area counts 0. The app shows a card under the map instead of the one-line "No route avoids every reported area" notice:
- **Another time of day**, only when it has at least 2 fewer reports on the chosen route than the time chosen (with Any time: when reports are most and fewest), always followed by "Fewer reports does not mean no risk".
- The card is folded to its title (red alert icon, "No route avoids every reported area") and opens on a tap. Inside: the description, the quieter time if there is one, and a button that compares the routes again for that time.
- Sharing is not repeated on the card: once the journey starts, the share bar on the journey card (a filled navy bar: send to the primary contact, or the share sheet) is the way to let someone follow.

Police stations stay on the map and the route cards, so the card does not repeat them.

The time-of-day counts are not given to Route Risk, so the advice does not mention other times: that would first need the figures in its tool output and in the audit's supported claims.

Timing: drive uses OSRM duration, which knows nothing of traffic (the app says so); walk uses OSRM duration only from a real foot profile (a self-hosted router in `OSRM_REGIONS`, or `OSRM_FOOT_PROFILE_AVAILABLE=true`), otherwise distance ÷ 1.35 m/s, because the public OSRM has only the car profile (`pedestrian_profile_available: false`).

## 3. Route agents: Route Risk, audited by Integrity

The route graph (`build_route_graph`) runs as a background job (`jobs.run_route_advice`) after the routes response is sent, never inside the request. It follows proposal 6.2:

```
routing tool output (times, distances, exposure facts)  ||  Integrity: corridor evidence assessment
  -> Route Risk looks into the routes with its own tools, picks one and drafts in the viewer's language,
     with that uncertainty and the traveller's extra-time choice
  -> Integrity audits the draft (structured verdict)
  -> rejected? Route Risk revises once on Integrity's message -> re-audit
  -> still rejected? text from tool output, shown with the reason no AI draft is used
```

**Case record (proposal 5.2).** The journeys module adds two orchestrator-owned sections to the case: `route_context` (mode, time of day, `extra_time`, language, how many areas sit around the start or destination) and `route_corridor` (per nearby area: report count, weight, avoidable). Neither carries coordinates or identity.

- **Integrity, corridor assessment** (`reasoning.assess_corridor`, run in parallel with the routing step): insufficient (no published area), limited (few or low-confidence reports) or sufficient (an area of 6+ reports at weight 0.6+). The orchestrator copies it to `case.evidence_quality`.
- **Route Risk** chooses among the allowed routes and says why that one over the others. It drafts deterministically by default; with `ROUTE_ADVICE_LLM_ENABLED=true`, `GROQ_API_KEY` and more than one route, a Groq-hosted model investigates, picks and drafts (with one route there is nothing to choose, so no model is asked, by either agent). With reports to weigh between several allowed routes it starts from a summary only (time, extra minutes, distance, areas passed, which routes are allowed) plus mode, time of day, extra-time choice and evidence quality, and chooses what to look at with its own tools (`journeys/agent_tools.py`, proposal 5.1):

  | Tool | Returns |
  |---|---|
  | `inspect_route(route_id)` | The reported areas along a route, most reports first (8 listed): reports behind each, incident types, concerns, usual time, newest report's age, km inside |
  | `compare_routes(route_id, other_route_id)` | Minutes, km inside areas and reports between two routes, and which areas are on both or only one |
  | `nearby_help(route_id)` | How many police stations are within 300 m of one route, and the first few passed with name, metres from the route and km from the start (no coordinates), with a note that they say nothing about incidents and that unmapped stations exist |

  Police stations may be mentioned as places to ask for help on the way. The prompt forbids using them to pick a route or to call one better, calmer or less risky, and the audit rejects a draft that mentions the police when no compared route has a station near it, or quotes a number of stations that no route has (`police_claims_hold`, rejected as `unfaithful_claim`; mentions are recognised in English, Sinhala and Tamil, numbers in English).

  The tools are offered through the model provider's native tool calling, and the answer is a call too (`recommend_route`). While investigating, the model must look at least once before the answer is offered. At most 3 lookups (`MAX_TOOL_CALLS`), each one more model call. An unknown tool or route gets an error back and still counts. The tools are deterministic, read this journey's routes only, change nothing, and see no coordinates, report text or identity. With nothing reported on any route no model is asked at all: it would only add claims the reports cannot support. With one allowed route there is nothing to decide or look into, so the facts are sent at once and only the answer is offered. With one allowed route the model is also told why it is the only one (`why_only_this_route`), and to claim no other advantage: shown choices may spend less distance near reports. If the provider refuses a reply during an investigation (`tool_use_failed`: usually a function that was not offered), the model is asked once more that way; a reply refused again counts as a failed check, not an unavailable model. The calls made are recorded (`route_risk.tool_calls`) and appear in the trace.

  The model writes advice to the traveller as bullet points, one per line (the app draws the bullets; asked for under 500 characters; the audit allows 900, and 1300 in Sinhala and Tamil): take this route and what that means for you, what you accept by taking it, and when another route might be your better pick, including whether it needs more than the extra time chosen (`beyond_extra_time`). The differences are worked out in code (`reasoning.comparisons`) and given to the model and the auditor, so neither subtracts. Of the lowest exposure it says nothing. The sentence with the approved phrase ("This route…" or "Another route has the lowest reported exposure") is written by the app from tool output, and any sentence of the model's about the lowest exposure is dropped: asked to include the phrase, it claimed it for whichever route it picked. The model and the audit say "this route" for the pick; the advice response replaces it with the route's name (`reasoning.name_route`), and the app says which route the advice is about, since another card may be selected.
- **Integrity, draft audit** (`reasoning.audit_route_advice`, deterministic, in the viewer's language) rejects drafts that claim safety, call a route secure, suitable or ideal (word lists per language; they need fluent review) or omit the approved phrase, exceed the length limit, name a route that was not compared, quote a count or number the tool output does not support, misstate in English the picked route's extra minutes or distance saved, or say it avoids areas it passes (`wrong_claim`). The app no longer shows "not enough data" (ARCHITECTURE section 1 asks for it; owner A removed it with the team's agreement): a route with no reports is labelled "No reports on it", and "About the map" says a blank space does not mean safety. A rejection is the proposal's structured message: `{"verdict": "reject", "reasons": ["unsafe_claim"], "required": "use 'lowest reported exposure' ..."}`. With `ROUTE_AUDIT_LLM_ENABLED=true`, a model faithfulness check runs on a model's draft after the rules pass (it also rejects incident types or times the listed areas do not show); it can only reject, and no answer counts as a rejection (`audit_unavailable` when the call itself failed).
- **Revision.** Route Risk reads the message: the model is told the reasons and what is required, gets what its earlier tool calls found, and answers in one further model call with no new tool calls; the deterministic path drops to the plainest supported statement. When the model audit could not be asked (`audit_unavailable`) there is no verdict to answer, so no revision is spent and the template is used at once.
- **Why the model audit is kept.** In the 4 December 2026 eval ([route_v2](evidence/diagnosis/route_v2/README.md)) it rejected drafts the rule audit had passed, for example one saying 0.9 km inside reported areas was "less than" another route's 0.4 km; the revision removed the claim. It does not catch every wrong claim, and with it the multi-agent route used 2.3 times the tokens of a single call without getting more advice approved. It stays opt-in. We also tried showing the reviser its rejected draft; it mostly repeated it, so that change was taken out ([rerun](evidence/diagnosis/route_v3_revision/README.md)).
- **Reuse.** Approved advice is remembered in the API process for an hour. A trip with the same rounded facts, language and situation gets it without a model call, after passing the deterministic audit against the new figures. Its trace holds one `advice_reused source_case=<id>` entry, as no agent ran.
- **Languages.** Advice is drafted and audited in en, si or ta (`language` on `POST /journeys/routes`; the app sends the language on screen). The approved phrase, the forbidden safety terms and every advice sentence per language are in `app/shared/locales/*.json`. English "safe" is rejected in every language.
- **Trace.** Every agent message (sender, receiver, content, time, latency) is stored with the advice record (`route_advice.trace`) for the trace viewer and evaluation. It never reaches the traveller.
- The app polls `GET /journeys/routes/{case_id}/advice` and shows the result apart from the tool reasoning, labelled **AI estimate**, with `evidence_quality`. `source: "template"` means the text comes from tool output, and `fallback_reason` says why: `single_route` ("Only one route to compare"), `nothing_reported` (no route enters a reported area, so no model is asked and the text says that this does not mean no risk), `ai_unavailable` (a model call failed), `check_failed` (the model's draft was not usable or did not pass), or null (no model switched on). The app words each differently and offers Retry for all but `single_route` and `nothing_reported`.

**Other owners' files touched for this (additive; defaults keep their behaviour):** D's `shared/schemas/case_record.py` and `agent_message.py` (new optional fields, including `RouteAreaFact`, `RouteToolOutput.areas`, `RouteToolOutput.police_nearby` and `help_points` (`HelpPointFact`), `RouteRiskOutput.tool_calls` and `model_failure`), the shared `hotspots.py` contract (report age and peak time) and `shared/locales/*.json` (route keys); C's `orchestrator/graphs.py` (route graph only) and `rules.py` (optional language); B's `integrity/agent.py` (route branch only; report audits unchanged) and `prompts.py`.

## 4. Live journey and sharing

**What is saved, and for how long.** Following a route happens on the phone. The app saves a journey on the server only when sharing starts, and Stop sharing or End journey deletes the journey, its link and the position at once. A link lasts the journey's expected time plus `SHARE_BUFFER_MINUTES` (60), up to `SHARE_MAX_MINUTES` (240). The cleanup (every `JOURNEY_PURGE_MINUTES`) deletes expired links and journeys left without one. Route advice records, which hold no coordinates or account id, are kept for the proposal's traces.

**Arrival.** Within 30 m, from a fix accurate to 30 m, the journey is marked arrived and the traveller is asked to confirm (`POST /journeys/{id}/arrival`). Until then the link shows "at the destination, not confirmed" with the position, suggests a call after 3 minutes, and stops after an hour. Confirming deletes the position and shows "confirmed arrived" for 30 minutes. "Keep sharing" restores the link's lifetime; the app then sends `detect_arrival: false`. The tracking page also warns when no new position has come for 2 minutes.

**Overdue.** A shared journey not yet at its destination is overdue from the expected time plus half of it, and at least 15 minutes more (`overdue_at` in `service.py`; generous, because walking times can be estimates). The server works it out, so it shows even if her phone stops sending: `GET /track/{token}` returns `overdue: true` and `call_suggested: true`, and the tracking page says "They have not arrived by the expected time. If you are unsure, call them." Her app hears it with the next position it sends (`overdue` on the journey response) and says her contact's page now suggests calling her. It is counted from when sharing started, with the whole route's time, so it errs late rather than early. Limits: only while sharing (the journey is saved on the server only then); a link ends at the journey's time plus an hour (4 hours at most), so on a very long journey the link can end first; the contact is told on the page, not by SMS (an automatic SMS needs a provider). An arrival is never overdue.

**On the phone.** The app asks "You've arrived. Stop sharing?", vibrates again after 3 minutes, and stops sharing after an hour without claiming an arrival. If End journey or Stop sharing cannot reach the server, the app says the link is still on. The journey in progress is kept in encrypted device storage, so after the app is closed it offers Resume, Stop sharing or End. The screen is kept awake for the whole journey, and while sharing a fresh position is sent at least every minute. Nothing is sent while the app is closed or in the background.

**Before a reported area.** The phone mentions an area before she is in it, using only the route and areas it already holds, so nothing new is sent to the server (`utils/approach.ts`, `hooks/useApproachWarnings.ts`).
- **On the route:** it looks ahead along the line, 300 m on foot or 1 km by car, for areas the route enters, and gives the distance along the route to the edge. An area beside the road that the route does not enter is not mentioned.
- **Off the route or with no route:** more than 60 m from the line, or in **Watch around me** (following with no destination; nothing is saved or shared), "ahead" is her direction of travel from recent fixes. An area is mentioned if it is within the look-ahead and either within 45° of that direction or across her straight path, or if it is within 100 m whatever the direction.
- **Once per area:** two short vibrations as it comes up, and one longer one on entering, after which "You are in a reported area" shows as before. An area is forgotten only 100 m beyond the look-ahead, so GPS jitter at the edge does not repeat it. Fixes less accurate than 100 m are not used.
- **What she can do:** Find another way (ends an unshared journey and compares routes again from her position to the same destination), Share my trip, or OK (hides that area until it is behind her).
- **Limits:** the warnings use the areas on the map, so they follow the time-of-day filter. They work only with the app open; there are no lock-screen alerts, which would need background location (off). There is no separate "you left your route" alert.

| Endpoint | Who | What |
|---|---|---|
| `POST /journeys/start` | signed-in traveller | Records the planned route, destination and ETA. Auto-ends after `JOURNEY_MAX_HOURS` (6) |
| `POST /journeys/{id}/location` | owner | Stores the position **only while a share is live**; detects arrival (30 m, accurate to 30 m) |
| `POST /journeys/{id}/arrival` | owner | Confirms arrival, or keeps sharing |
| `POST /journeys/{id}/stop` | owner | Ends the journey, revokes shares, **deletes** the shared position |
| `POST /share-sessions` | owner | New tokenised link (replaces any previous one). Journey time + 60 min, max 240, never beyond the journey |
| `POST /share-sessions/{id}/stop` | owner | Stops sharing without ending the journey |
| `GET /track/{token}` | link holder | Status, route, destination label, latest position and accuracy, expiry, whether to call (`call_suggested`) and whether she is overdue. No account or report data |
| `GET /t/{token}` | link holder | Static tracking page that polls `/track/{token}` every 5 s: full-screen map with the travelled part marked, and a card with the state, progress, an estimated time left (only while positions are current), warnings and expiry |

Privacy rules held in code: 256-bit tokens stored only as SHA-256; only the latest shared position is kept (one `share_points` row), never a track log; unknown, expired and stopped tokens give the identical 404; `/track` and `/t` send `no-store`, `no-referrer`, `noindex`, and the page has a nonce CSP with no token embedded server side; another traveller's journey answers 404, like a missing one.

**Country config.** `GET /journeys/config?country=lk` returns the country record's map bounds, default centre and zoom, enabled travel modes and languages. The mobile Safety Map reads it at start-up for its start view and Walk/Drive choices (a single enabled mode hides the toggle), so another country is a config row, not a code change.

**The rules narrow, the agent recommends.** Reported exposure comes first, and only `allowed` routes (step 6 of section 2) may be chosen. The quickest allowed route is the rules' default. With `ROUTE_ADVICE_LLM_ENABLED=true` and `GROQ_API_KEY`, Route Risk's model picks one allowed route and gives its reason; it may prefer a few extra minutes that clearly cut the distance or reports passed. Integrity rejects a pick outside the allowed set (`pick_not_allowed`) or advice recommending any other route. If there is one route, or the model is off, fails or its draft is rejected twice, the fallback of proposal 6.2 is shown: the rule-written reasoning from tool output (`source: "template"`), with the rules' suggested route. `GET /journeys/routes/{case_id}/advice` returns `recommended_route_id` and `picked_by` (`ai` or `rules`), and the app marks that route and says when no AI was used.

The model client waits once when Groq answers "rate limited" with 10 seconds or less to wait. A comparison with tool calls takes up to four drafting calls and an audit, so on the free tier (8,000 tokens a minute and 200,000 a day for `openai/gpt-oss-20b`) expect only a comparison or two a minute; beyond that the template is shown. A failed call is logged with its status and the provider's short error code only (`route model call failed: http_429 rate_limit_exceeded`).

**Retention and expiry.** The app can fetch an advice for one hour. The row, with its case record and trace, is kept `ROUTE_TRACE_RETENTION_DAYS` (30). The API deletes expired positions, journeys and advice every `JOURNEY_PURGE_MINUTES` (5).

**Own routing server (optional).** Without it the app uses the public OSRM, which routes cars only, so walking follows roads. `infra/osrm` runs a Sri Lanka car router and foot router instead, on the computer that runs the backend (the app on a phone needs nothing). The foot profile also walks trunk roads (`prepare.sh` adds them): the stock profile leaves them out, and many Colombo main roads are tagged that way.

Setup, testing and troubleshooting for each team member's computer: [own-routing-server.md](own-routing-server.md). The instance is chosen by the country record's `routing_region`.

**Place search** uses Photon, not Nominatim: the public Nominatim service does not permit search-as-you-type. Photon returns names in English or the local default only.

**Replay.** The route job stores the whole case record beside the advice (`route_advice.case_record`, migration `013_route_advice_case_record.sql`). A recorded journey can be replayed through one agent, with the orchestrator's own boundary checks and nothing written back:

```
python -m app.modules.journeys.replay <case_id> integrity_corridor | route_risk | integrity_audit
```

Replay works while the advice row is kept (until it expires).

**Storage.** `app/db/migrations/012_journeys_sharing.sql` was applied to the project database as 007; it needs owner B's review. `SupabaseJourneyStore` is written against it. In `APP_ENV=dev|test` without Supabase, an in-process store is used (lost on restart, single worker only).

## 5. Mobile (`frontend/src/features/safety`)

| File | Role |
|---|---|
| `screens/SafetyMapScreen.tsx` | Composition |
| `components/JourneyPlanner.tsx`, `PlaceSearchField.tsx` | From/To search (debounced; "search unavailable" distinct from "no results"), walk/drive |
| `components/TimeSelect.tsx`, `ExtraTimeSelect.tsx` | One row in the planner: the time of day (chosen from a sheet) and three buttons for the most extra time |
| `components/StartJourneyButton.tsx` | Starts the chosen route from the map's bottom corner; before any routes are compared, **Watch around me** in the same place |
| `components/TripOptions.tsx`, `OptionTile.tsx` | Under the map, when it matters: the longer route, or the way back |
| `components/RouteTray.tsx`, `RouteCarousel.tsx` | Route cards fixed at the foot of the screen (Suggested badge); during a journey they are tucked under the live card, shown by dragging it up (`JourneyDock.tsx`) |
| `components/AdviceText.tsx`, `utils/adviceText.ts` | The advice as a main message and points, with figures and route names in bold; text without line breaks is split into sentences |
| `components/RouteComparisonCard.tsx` | Three-way "no recommendation" notice (left out when every route is exposed, as the card below says it), area, geometry and traffic notes, AI advice panel |
| `components/ExposedRouteSupport.tsx`, `utils/quieterTime.ts` | When every route is exposed: folded card that opens to another time of day with clearly fewer reports |
| `components/MapLabels.tsx` (`HelpPointPin`), `RouteTray.tsx` | Police station pins on the map for the chosen route; "N police stations nearby" on each route card |
| `components/SafetyMapCanvas.tsx` | Areas, labels, routes, **moving position dot** with accuracy ring, camera follow, opens framed on areas |
| `components/JourneyPanel.tsx`, `hooks/useLiveJourney.ts` | Start/end, time and distance left, "reported area ahead" with its actions, "you are in a reported area", share to the primary emergency contact (SMS draft) or the share sheet (a filled navy bar, so it is easy to find), stop sharing, arrival question, "you are later than expected" when the server says she is overdue, resume after the app was closed |
| `utils/approach.ts`, `hooks/useApproachWarnings.ts` | Which areas are coming up (along the route, or by direction of travel), once per area, with the vibrations |
| `storage/journeyMemory.ts` | The journey in progress, encrypted on the device |
| `hooks/useRouteAdvice.ts` | Polls advice (capped at ~1 minute) |

Interface decisions: the time filter defaults to the current period; map taps never change the planned journey; colour never carries meaning alone; unknown category codes degrade to a neutral label. The position is sent only while sharing, at most every 10 s; the route and destination freeze at start; mock mode runs the moving dot offline but says sharing needs the backend rather than faking a link.

## 6. Configuration

Names are in `.env.example`: `OSRM_BASE_URL`, `OSRM_FOOT_PROFILE_AVAILABLE`, `OSRM_TIMEOUT_SECONDS`, `PHOTON_BASE_URL`, `PHOTON_TIMEOUT_SECONDS`, `TRACKING_PAGE_BASE_URL` (public origin for links; required outside `APP_ENV=dev`, where empty uses the request origin), `ROUTE_REQUESTS_PER_MINUTE`, `PLACE_SEARCH_REQUESTS_PER_MINUTE`, `JOURNEY_PURGE_MINUTES`, `ROUTE_TRACE_RETENTION_DAYS`, `OSRM_REGIONS`, `JOURNEY_STORE` (`memory` keeps journeys in-process in dev even with Supabase configured, until migration 012 is applied), `SHARE_BUFFER_MINUTES`, `SHARE_MAX_MINUTES`, `JOURNEY_MAX_HOURS`, `ROUTE_ADVICE_LLM_ENABLED`, `ROUTE_ADVICE_MODEL`, `ROUTE_AUDIT_LLM_ENABLED`, `HOTSPOT_AREA_NAMES_ENABLED`.

## 7. Known limits

**Open endpoints.** Planning a route and searching places need no account. Each is limited per address (20 and 60 a minute), counted inside one backend process: workers count separately, a restart forgets, and behind a proxy every caller may share the proxy's address. Route advice is saved and written only for a signed-in traveller; others get the comparison and are told advice is not available. Tracking tokens are removed from access logs.

1. Migrations 012-014 are applied (as 007-009, their numbers before a renumbering). Journeys, sharing and route advice were checked end to end through `SupabaseJourneyStore` on 4 December 2026 with `scripts/check_journeys_supabase.py --real-database` (25 checks: plan, start with a real access token, share, tracking page, location updates, stop, expiry, row deletion). It does not cover the arrival prompt, the periodic purge or the mobile app. The `hotspot_eligible_reports` read has also been run against it.
2. Public OSRM and Photon are demo services (rate-limited, no foot profile). Production needs the self-hosted OSRM in `infra/osrm`, hosted with the backend. No router here knows about traffic, so driving times are optimistic in busy streets.
3. Anomaly flags are heuristics and nobody reviews them: identical reports can be independent accounts of one event, and a genuine report flagged by mistake stays off the map. Duplicate checks compare the original and English text for the same wording, or at least 80% shared words with matching time and area; reworded or badly translated reports can be missed.
4. "Accepted" is not "verified": a report that needed no review has not been checked by a person. Live location is sent only while the app is open.
5. Route advice runs on FastAPI `BackgroundTasks` directly, because `core.db.enqueue_job` only accepts the `report_analysis` stub today.
6. New Sinhala/Tamil strings (mobile reasons, sharing, tracking page, route advice phrases in `shared/locales`, the every-route-exposed card, police stations and the overdue warning) need fluent review.
7. Hotspots reflect reporting, not danger. Absence of reports is absence of evidence.
8. Police stations come from volunteer-mapped OpenStreetMap data: some may be missing, moved or closed, and the file is a snapshot. A station near a route says nothing about incidents on it. The SOS screen's nearby-police lookup (another owner's) is still a placeholder; it could reuse the same data with a lookup near her position.
9. "Fewer reports" at another time of day can mean too few reports to form an area at that time, not that the time is quieter. The card says fewer reports, never safer.

### Not built yet

- **Routing time limit and resilience.** Each OSRM call has its own timeout (`OSRM_TIMEOUT_SECONDS`), but a whole comparison has no overall limit, its extra calls run one after another, and there is no circuit breaker, so a router that is down is tried again on every request. Needed: an overall time limit, parallel calls with a breaker, and a hosted copy of our own OSRM (today it is optional and runs on the backend's computer).
- **Advice left pending.** The advice job lives in the backend process, so a restart can leave its row pending. The app stops asking after about a minute and says advice is unavailable; the backend itself does not yet treat advice pending for about 2 minutes as unavailable.
- **Dependencies.** Upgrades, a hashed lock file for the Python requirements (versions are pinned, without hashes), and `pip-audit` and `npm audit` in CI are still to do; the repository has no CI workflow.
